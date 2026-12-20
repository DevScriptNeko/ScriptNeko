"""Build the pinned optional Windows Crunch bridge from corresponding sources.

SPDX-License-Identifier: GPL-3.0-only
No downloads, package installation, game execution or recursive cleanup.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape
from zipfile import ZipFile

COMMIT = "8708900eca8ec609d279270e72936258f81ddfb7"
ARCHIVE_SHA = "0701b1dd76d254698ad0cea4a19efee1deab9966487305afdd724d0f2f5ed32b"


def run(args, log, env=None):
    result = subprocess.run(
        [str(a) for a in args],
        stdout=log,
        stderr=subprocess.STDOUT,
        check=False,
        env=env,
    )
    if result.returncode:
        raise SystemExit(
            f"Native Crunch build failed ({result.returncode}); inspect {log.name}"
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--archive", type=Path, required=True, help="Pinned upstream git-archive ZIP"
    )
    p.add_argument(
        "--work-dir", type=Path, required=True, help="New empty build directory"
    )
    p.add_argument(
        "--output-dir", type=Path, required=True, help="DLL and license destination"
    )
    p.add_argument("--msbuild", type=Path)
    p.add_argument("--crt", choices=("static", "dynamic"), default="dynamic")
    p.add_argument(
        "--exact-only",
        action="store_true",
        default=True,
        help="Omit lossy RGBA compressor (default)",
    )
    p.add_argument(
        "--include-lossy-encoder",
        action="store_false",
        dest="exact_only",
        help="Development-only alternative; requires a separate runtime closure audit",
    )
    a = p.parse_args()
    upstream_config = "Release_DLL" if a.crt == "dynamic" else "Release"
    runtime = "MultiThreadedDLL" if a.crt == "dynamic" else "MultiThreaded"
    target_name = "scriptneko_crunch_md" if a.crt == "dynamic" else "scriptneko_crunch"
    if sys.platform != "win32":
        p.error(
            "This build recipe qualifies Windows x64; a Linux recipe is not yet qualified"
        )
    archive = a.archive.resolve(strict=True)
    if sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA:
        p.error("Upstream source archive does not match the reviewed commit archive")
    work = a.work_dir.resolve()
    if work.exists() and any(work.iterdir()):
        p.error(
            "Build directory must be new or empty; existing files are never removed"
        )
    work.mkdir(parents=True, exist_ok=True)
    source = work / "upstream"
    source.mkdir()
    with ZipFile(archive) as z:
        if sum(i.file_size for i in z.infolist()) > 64 * 1024**2:
            p.error("Upstream source archive exceeds its extraction bound")
        for i in z.infolist():
            target = (source / i.filename).resolve()
            if (
                not target.is_relative_to(source)
                or (i.external_attr >> 16) & 0o170000 == 0o120000
            ):
                p.error("Source archive contains a link or escaping pathname")
        z.extractall(source)
    if a.exact_only:
        # Match the checked bridge's geometry limit. Keep the 32 Mi-pixel budget.
        header_path = source / "inc/crnlib.h"
        header_text = header_path.read_text(encoding="utf8")
        original_limit = "  cCRNMaxLevelResolution = 4096,"
        if header_text.count(original_limit) != 1:
            p.error("Unexpected dimension declaration")
        header_path.write_text(header_text.replace(
            original_limit, "  cCRNMaxLevelResolution = 8192, // modified by ScriptNeko for tall BC3"
        ), encoding="utf8")
    tools = Path(__file__).resolve().parent
    header = source / "crnlib/crn_comp.h"
    original = header.read_text(encoding="utf8")
    needle = "  virtual void compress_deinit();"
    if original.count(needle) != 1:
        p.error("Pinned public compiler declaration did not match")
    header.write_text(
        original.replace(
            needle,
            needle
            + "\n  // ScriptNeko GPL extension: exact native blocks, no quantization.\n  bool scriptneko_pack_blocks(const crn_comp_params& params, const uint8* blocks, uint32 bytes);",
        ),
        encoding="utf8",
    )
    compiler = source / "crnlib/crn_comp.cpp"
    if a.exact_only:
        text = compiler.read_text(encoding="utf8")
        start = "bool crn_comp::compress_pass(const crn_comp_params& params, float* pEffective_bitrate) {"
        stop = "  return status;\n}\n\nvoid crn_comp::compress_deinit()"
        if text.count(start) != 1 or text.count(stop) != 1:
            p.error("Pinned compressor boundary changed")
        text = text.replace(
            start,
            start
            + "\n// ScriptNeko exact-only bridge: omit lossy quantization entry point.\n#ifdef SN_CRUNCH_EXACT_ONLY\n  return false;\n#else",
            1,
        )
        text = text.replace(
            stop, "  return status;\n#endif\n}\n\nvoid crn_comp::compress_deinit()", 1
        )
        compiler.write_text(text, encoding="utf8")
    with compiler.open("a", encoding="utf8") as stream:
        stream.write(
            '\n// ScriptNeko GPL extension; original upstream implementation unchanged.\n#include "scriptneko_crunch_blocks.inl"\n'
        )
    shutil.copyfile(
        tools / "scriptneko_crunch_blocks.inl",
        source / "crnlib/scriptneko_crunch_blocks.inl",
    )
    build_env = os.environ.copy()
    if a.exact_only:
        build_env["_CL_"] = build_env.get("_CL_", "") + " /DSN_CRUNCH_EXACT_ONLY"
    msbuild = a.msbuild
    if msbuild is None:
        vswhere = (
            Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
            / "Microsoft Visual Studio/Installer/vswhere.exe"
        )
        found = subprocess.run(
            [
                str(vswhere),
                "-latest",
                "-products",
                "*",
                "-requires",
                "Microsoft.Component.MSBuild",
                "-find",
                "MSBuild/**/Bin/MSBuild.exe",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        paths = found.stdout.strip().splitlines()
        if not paths:
            p.error("Install the Visual Studio C++ build tools or provide --msbuild")
        msbuild = Path(paths[0])
    with (work / "build.log").open("w", encoding="utf8") as log:
        run(
            [
                msbuild,
                source / "crnlib/crnlib.2010.vcxproj",
                "/p:Configuration=" + upstream_config,
                "/p:Platform=x64",
                "/p:PlatformToolset=v143",
                "/p:WindowsTargetPlatformVersion=10.0",
                "/v:minimal",
                "/nologo",
            ],
            log,
            build_env,
        )
        lib = source / (
            "crnlib/lib/VC9/Release_DLL/x64/crnlib_DLL_x64_VC9.lib"
            if a.crt == "dynamic"
            else "crnlib/lib/VC9/Release/x64/crnlib_x64_VC9.lib"
        )
        if not lib.is_file():
            p.error("Native upstream static library was not produced")
        output = work / "bridge"
        output.mkdir()
        project = work / "bridge.vcxproj"
        includes = escape(str(source / "inc") + ";" + str(source / "crnlib"))
        project.write_text(
            f"""<Project DefaultTargets="Build" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">
<ItemGroup Label="ProjectConfigurations"><ProjectConfiguration Include="Release|x64"><Configuration>Release</Configuration><Platform>x64</Platform></ProjectConfiguration></ItemGroup>
<Import Project="$(VCTargetsPath)\\Microsoft.Cpp.Default.props" />
<PropertyGroup Label="Configuration"><ConfigurationType>DynamicLibrary</ConfigurationType><PlatformToolset>v143</PlatformToolset><CharacterSet>Unicode</CharacterSet><WindowsTargetPlatformVersion>10.0</WindowsTargetPlatformVersion></PropertyGroup>
<Import Project="$(VCTargetsPath)\\Microsoft.Cpp.props" />
<PropertyGroup><OutDir>{escape(str(output))}\\</OutDir><IntDir>{escape(str(output/'obj'))}\\</IntDir><TargetName>{target_name}</TargetName></PropertyGroup>
<ItemDefinitionGroup><ClCompile><Optimization>MaxSpeed</Optimization><RuntimeLibrary>{runtime}</RuntimeLibrary><AdditionalIncludeDirectories>{includes}</AdditionalIncludeDirectories><PreprocessorDefinitions>WIN32;NDEBUG;_WINDOWS;%(PreprocessorDefinitions)</PreprocessorDefinitions></ClCompile><Link><OptimizeReferences>true</OptimizeReferences><EnableCOMDATFolding>true</EnableCOMDATFolding><GenerateDebugInformation>false</GenerateDebugInformation><AdditionalDependencies>{escape(str(lib))};winmm.lib;user32.lib;gdi32.lib;shell32.lib;advapi32.lib;%(AdditionalDependencies)</AdditionalDependencies></Link></ItemDefinitionGroup>
<ItemGroup><ClCompile Include="{escape(str(tools/'native_crunch_bridge.cpp'))}" /></ItemGroup>
<Import Project="$(VCTargetsPath)\\Microsoft.Cpp.targets" /></Project>""",
            encoding="utf8",
        )
        run(
            [
                msbuild,
                project,
                "/p:Configuration=Release",
                "/p:Platform=x64",
                "/v:minimal",
                "/nologo",
            ],
            log,
            build_env,
        )
    destination = a.output_dir.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    dll = output / (target_name + ".dll")
    shutil.copyfile(dll, destination / dll.name)
    shutil.copyfile(source / "license.txt", destination / "CRUNCH-LICENSE.txt")
    report = dict(
        upstream_commit=COMMIT,
        upstream_archive_sha256=ARCHIVE_SHA,
        dll_sha256=sha256(dll.read_bytes()).hexdigest(),
        platform="windows-x86_64",
        static_crt=a.crt == "static",
        exact_only=a.exact_only,
        modified_resolution_limit=8192 if a.exact_only else None,
        original_bridge=True,
        original_exact_block_extension=True,
        game_files_used=False,
    )
    (destination / "crunch-build-receipt.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
