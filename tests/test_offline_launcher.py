"""GUI launch policy and private shutdown contract; no production data or browser."""
import io
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'tools'),str(ROOT/'src')]
import offline_launcher as launcher
from scriptneko.bootstrap.launcher_control import install_launcher_control
from offline_splash import (Splash, NativeCanvas, NativeFrame, wordmark_positions, control_at, MASCOT_BOUNDS,
                            application_version, composition_scale, contain_rect, WIDTH, HEIGHT, DESIGN_WIDTH, DESIGN_HEIGHT)


class FakeSplash:
    def __init__(self,*args,**kw):
        self.end=threading.Event();self.messages=[];self.ready=False;self.failure=None;self.closed=0
    def set_callbacks(self,opened,stop):self.opened,self.stop=opened,stop
    def update(self,*text):self.messages.append(text)
    def finish(self):self.ready=True;self.stop()
    def close(self):self.closed+=1;self.end.set()
    def restarting(self):self.ready=False;self.messages.append(('restart',))
    def fail(self,*text):self.failure=text;self.end.set()
    def run(self):
        if not self.end.wait(5):raise AssertionError('Launcher did not finish')


class FakeProcess:
    def __init__(self,output,*,exit_code=None):
        self.stdout=io.StringIO(output);self.code=exit_code
        self.stdin=Mock();self.stdin.write.side_effect=self.stop
    def stop(self,text):
        if text!='SCRIPTNEKO_EXIT_V1\n':raise AssertionError(text)
        self.code=0
    def poll(self):return self.code
    def wait(self):return self.code


class LauncherPolicyTests(unittest.TestCase):
    def test_only_explicit_cli_operations_request_console(self):
        self.assertTrue(launcher.cli_operation(['--recovery','diagnose']))
        for name in launcher.CLI_OPERATIONS:self.assertTrue(launcher.cli_operation([name]))
        self.assertTrue(launcher.cli_operation(['--profile','team']))
        self.assertTrue(launcher.cli_operation(['--profile=team']))
        self.assertFalse(launcher.cli_operation([]))
        self.assertFalse(launcher.cli_operation(['--data-dir','a folder','--port','20200']))

    def test_console_attach_skips_onefile_wrapper_to_real_invoker(self):
        kernel=Mock();kernel.AttachConsole.side_effect=[False,False,True]
        result=launcher.attach_cli_console(kernel,ancestors=[(100,'ScriptNeko.exe'),(101,'python.exe')],executable='ScriptNeko.exe')
        self.assertEqual(result,'ancestor')
        self.assertEqual([c.args[0] for c in kernel.AttachConsole.call_args_list],[0xffffffff,100,101])
        kernel.AllocConsole.assert_not_called()

    def test_console_attach_never_walks_beyond_original_gui_invoker(self):
        kernel=Mock();kernel.AttachConsole.return_value=False
        result=launcher.attach_cli_console(kernel,ancestors=[(100,'ScriptNeko.exe'),(101,'explorer.exe'),(102,'unrelated.exe')],executable='ScriptNeko.exe')
        self.assertEqual(result,'allocated')
        self.assertEqual([c.args[0] for c in kernel.AttachConsole.call_args_list],[0xffffffff,100,101])
        kernel.AllocConsole.assert_called_once()

    def test_attached_cli_parent_never_allocates_new_console(self):
        kernel=Mock();kernel.AttachConsole.return_value=True
        self.assertEqual(launcher.attach_cli_console(kernel,ancestors=[],executable='ScriptNeko.exe'),'parent')
        kernel.AllocConsole.assert_not_called()

    def test_local_listener_mapping(self):
        self.assertEqual(launcher.listener_origin(['--host','::'],None,20200),'http://[::1]:20200')
        self.assertEqual(launcher.listener_origin(['--host=0.0.0.0'],None,20200),'http://127.0.0.1:20200')

    def test_configured_host_precedence_without_app_imports(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{},clear=True):
            (Path(tmp)/'config.json').write_text(json.dumps({'SERVER_HOST':'127.0.0.2','SECRET_KEY':'never-log'}))
            self.assertEqual(launcher.listener_origin([],tmp,20201),'http://127.0.0.2:20201')
            self.assertEqual(launcher.listener_origin(['--host','localhost'],tmp,20201),'http://127.0.0.1:20201')

    def test_health_requires_exact_response_and_ignores_proxy(self):
        response=Mock(status=200);response.read.return_value=b'{"status":"ready"}'
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        with patch.object(launcher,'build_opener') as make:
            make.return_value.open.return_value=response
            self.assertTrue(launcher.health_ready('http://127.0.0.1:20201'))
            self.assertEqual(make.call_args.args[0].proxies,{})
            response.read.return_value=b'{"status":"not-ready"}'
            self.assertFalse(launcher.health_ready('http://127.0.0.1:20201'))

    def test_hidden_child_waits_for_own_milestone_and_health(self):
        child=FakeProcess('ScriptNeko data directory: nowhere\nhttp://127.0.0.1:20205/setup#token=secret-token\nScriptNeko: local profile, port 20205\n')
        events=[];pop=Mock(return_value=child);probe=Mock(side_effect=[False,True]);splash=FakeSplash()
        code=launcher.graphical_start(['python','entry'],[],splash_factory=lambda *a,**kw:splash,
            popen=pop,probe=probe,log=lambda *a:events.append(a))
        self.assertEqual(code,0);self.assertTrue(splash.ready)
        self.assertGreaterEqual(probe.call_count,2)
        self.assertEqual(pop.call_args.kwargs['creationflags'],getattr(launcher.subprocess,'CREATE_NO_WINDOW',0))
        self.assertEqual(pop.call_args.kwargs['env']['SCRIPTNEKO_LAUNCHER_CONTROL'],'stdin-v1')
        self.assertNotIn('secret-token',repr(events)+repr(splash.messages))
        child.stdin.write.assert_called_once_with('SCRIPTNEKO_EXIT_V1\n')

    def test_foreign_health_does_not_establish_ownership(self):
        child=FakeProcess('Cannot listen on port 20134: port occupied or address unavailable.\n',exit_code=1)
        splash=FakeSplash();probe=Mock(return_value=True)
        code=launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=lambda *a,**kw:child,probe=probe,log=lambda *a:None)
        self.assertEqual(code,1);probe.assert_not_called();self.assertFalse(splash.ready)
        self.assertIn('occupied',splash.failure[1])

    def test_early_user_exit_is_buffered_for_safe_shutdown(self):
        splash=FakeSplash();child=FakeProcess('')
        def pop(*a,**kw):splash.stop();return child
        self.assertEqual(launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=pop,probe=lambda *a:False,log=lambda *a:None),0)
        self.assertFalse(splash.ready);child.stdin.write.assert_called_once()

    def test_log_only_accepts_finite_events(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'LOCALAPPDATA':tmp}):
            log=launcher.launcher_log('startup_failed',2)
            self.assertIn('startup_failed exit=2',log.read_text())
            with self.assertRaises(ValueError):launcher.launcher_log('setup#token=never')
            self.assertNotIn('token',log.read_text())

    def test_failed_child_spawn_becomes_safe_error(self):
        splash=FakeSplash()
        def pop(*a,**kw):raise OSError('secret-token-in-exception')
        self.assertEqual(launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=pop,log=lambda *a:None),2)
        self.assertNotIn('secret-token',repr(splash.failure))

    def test_setup_capability_accepts_only_own_loopback_and_stays_out_of_log(self):
        origin='http://127.0.0.1:20205';token='A'*64
        self.assertTrue(launcher.valid_setup_url(origin+'/setup#token='+token,origin))
        for url in ['http://other.example/setup#token='+token,origin+'/setup?token='+token,
                    origin+'/setup#token='+token+'&extra=yes',origin+'/setup#token=short']:
            self.assertFalse(launcher.valid_setup_url(url,origin))
        self.assertFalse(launcher.valid_setup_url('http://example.com/setup#token='+token,'http://example.com'))

    def test_restart_requires_marker_and_exit_and_resets_listener(self):
        first=FakeProcess('ScriptNeko data directory: unused\nScriptNeko: local profile, port 20206\n'+launcher.RESTART_MARKER+'\n',exit_code=75)
        second=FakeProcess('ScriptNeko: local profile, port 20207\n')
        pop=Mock(side_effect=[first,second]);probe=Mock(return_value=True);splash=FakeSplash()
        self.assertEqual(launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=pop,probe=probe,log=lambda *a:None),0)
        self.assertEqual(pop.call_count,2);self.assertIn(('restart',),splash.messages)
        self.assertEqual(probe.call_args.args[0],'http://127.0.0.1:20207')
        self.assertEqual(first.stdin.close.call_count,1);second.stdin.write.assert_called_once()

    def test_unpaired_marker_or_exit_never_restarts(self):
        for output,code in [(launcher.RESTART_MARKER+'\n',1),('',75)]:
            child=FakeProcess(output,exit_code=code);pop=Mock(return_value=child);splash=FakeSplash()
            launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
                popen=pop,probe=lambda *a:False,log=lambda *a:None)
            pop.assert_called_once();self.assertIsNotNone(splash.failure)

    def test_restart_is_bounded_to_three_per_minute(self):
        pop=Mock(side_effect=[FakeProcess(launcher.RESTART_MARKER+'\n',exit_code=75) for _ in range(4)])
        splash=FakeSplash()
        launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=pop,probe=lambda *a:False,log=lambda *a:None)
        self.assertEqual(pop.call_count,4);self.assertIn('too many',splash.failure[1])

    def test_exit_during_restart_handoff_never_spawns_replacement(self):
        child=FakeProcess(launcher.RESTART_MARKER+'\n',exit_code=75);splash=FakeSplash()
        def pop(*a,**kw):splash.stop();return child
        wrapped=Mock(side_effect=pop)
        launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=wrapped,probe=lambda *a:False,log=lambda *a:None)
        wrapped.assert_called_once();self.assertIsNone(splash.failure)

    def test_exit_from_restarting_callback_never_admits_next_child(self):
        class ExitOnRestart(FakeSplash):
            def restarting(self):super().restarting();self.stop()
        splash=ExitOnRestart()
        child=FakeProcess(launcher.RESTART_MARKER+'\n',exit_code=75)
        pop=Mock(return_value=child)
        self.assertEqual(launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=pop,probe=lambda *a:False,log=lambda *a:None),0)
        pop.assert_called_once();self.assertIsNone(splash.failure)

    def test_tray_exit_after_failed_child_closes_error_view(self):
        splash=FakeSplash();child=FakeProcess('Data directory is in use.\n',exit_code=1)
        launcher.graphical_start(['python'],[],splash_factory=lambda *a,**kw:splash,
            popen=lambda *a,**kw:child,probe=lambda *a:False,log=lambda *a:None)
        self.assertIsNotNone(splash.failure);self.assertEqual(splash.closed,0)
        splash.stop();self.assertEqual(splash.closed,1)


class PrivateControlTests(unittest.TestCase):
    def runtime(self):
        runtime=Mock();runtime.closing=threading.Event()
        runtime.close.side_effect=runtime.closing.set
        return runtime

    def test_inactive_without_windows_and_explicit_opt_in(self):
        runtime=self.runtime();stream=Mock()
        for platform,env in [('posix',{'SCRIPTNEKO_LAUNCHER_CONTROL':'stdin-v1'}),('nt',{}),('nt',{'SCRIPTNEKO_LAUNCHER_CONTROL':'wrong'})]:
            self.assertIsNone(install_launcher_control(runtime,Mock(),stream=stream,platform=platform,environ=env))
        stream.readline.assert_not_called()

    def test_only_fixed_command_is_accepted_and_shutdown_order(self):
        runtime=self.runtime();server=Mock();order=[]
        runtime.close.side_effect=lambda:order.append('runtime')
        server.close.side_effect=lambda:order.append('server')
        install_launcher_control(runtime,server,stream=io.StringIO('something else\nSCRIPTNEKO_EXIT_V1\n'),platform='nt',
            environ={'SCRIPTNEKO_LAUNCHER_CONTROL':'stdin-v1'},spawn=lambda fn:fn())
        self.assertEqual(order,['runtime','server'])

    def test_parent_eof_gracefully_stops_owned_server(self):
        runtime=self.runtime();server=Mock()
        install_launcher_control(runtime,server,stream=io.StringIO(''),platform='nt',
            environ={'SCRIPTNEKO_LAUNCHER_CONTROL':'stdin-v1'},spawn=lambda fn:fn())
        runtime.close.assert_called_once();server.close.assert_called_once()

    def test_overlong_command_is_rejected(self):
        runtime=self.runtime();server=Mock()
        install_launcher_control(runtime,server,stream=io.StringIO('x'*1000+'SCRIPTNEKO_EXIT_V1\n'),platform='nt',
            environ={'SCRIPTNEKO_LAUNCHER_CONTROL':'stdin-v1'},spawn=lambda fn:fn())
        runtime.close.assert_not_called();server.close.assert_not_called()

    def test_stop_before_event_loop_start_is_safe(self):
        # ServerLifecycle's own close-before-run contract is tested separately.
        runtime=self.runtime();server=Mock()
        thread=install_launcher_control(runtime,server,stream=io.StringIO('SCRIPTNEKO_EXIT_V1\n'),platform='nt',
            environ={'SCRIPTNEKO_LAUNCHER_CONTROL':'stdin-v1'})
        thread.join(2);self.assertFalse(thread.is_alive());server.close.assert_called_once()

    def test_gui_restart_returns_to_owner_instead_of_windows_crt_exec(self):
        from scriptneko.adapters import process_control as control
        with patch.object(control.os,'name','nt'),patch.dict(os.environ,{'SCRIPTNEKO_LAUNCHER_CONTROL':'stdin-v1'}), \
             patch.object(control.os,'_exit',side_effect=SystemExit(75)) as leave, \
             patch.object(control.os,'execv') as execute,patch('builtins.print') as output:
            with self.assertRaises(SystemExit):control._exec_source()
        leave.assert_called_once_with(75);execute.assert_not_called()
        output.assert_called_once_with(launcher.RESTART_MARKER,flush=True)


class NativeSplashLayoutTests(unittest.TestCase):
    def test_supersampling_restores_scale_after_failure(self):
        splash=object.__new__(Splash);splash.scale=.625
        splash._static_scene=Mock(side_effect=OSError('Synthetic drawing failure'))
        with self.assertRaises(OSError):splash._scene(None)
        self.assertEqual(splash.scale,.625)

    def test_version_uses_pinned_application_metadata_in_source_and_frozen_modes(self):
        import build_offline_launcher
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'pyproject.toml').write_text('[project]\nversion="1.2.3.dev4"\n')
            self.assertEqual(application_version(source_root=root),'1.2.3.dev4')
            version,resource=build_offline_launcher.version_resource(root)
            (root/'scriptneko-version.json').write_bytes(resource)
            self.assertEqual(version,'1.2.3.dev4')
            self.assertEqual(application_version(frozen_root=root),version)
            (root/'pyproject.toml').write_text('[project]\nversion="bad\\ntext"\n')
            self.assertEqual(application_version(source_root=root),'')
            with self.assertRaises(ValueError):build_offline_launcher.version_resource(root)
            for raw in [b'{}',b'{"version": ["bad"]}',b'{"version":"bad\\ntext"}',b'x'*4097]:
                (root/'scriptneko-version.json').write_bytes(raw)
                self.assertEqual(application_version(frozen_root=root),'')
        import tomllib
        self.assertEqual(application_version(),tomllib.loads((ROOT/'pyproject.toml').read_text('utf8'))['project']['version'])

    def test_explorer_uses_release_candidate_tag_and_numeric_components(self):
        from build_offline_launcher import explorer_version
        resource = explorer_version('1.0.0rc1')
        self.assertIn('filevers=(1, 0, 0, 1)', resource)
        self.assertIn("StringStruct('ProductVersion', '1.0.0rc1')", resource)
        self.assertIn("StringStruct('FileVersion', '1.0.0rc1')", resource)
        self.assertIn('flags=2,', resource)
        self.assertIn('flags=0,', explorer_version('1.0.0'))
        self.assertIn('flags=2,', explorer_version('1.0.0.dev1'))
        for invalid in ['65536.0.0', '0.0.1rc65536', "1.2.3')"]:
            with self.assertRaises(ValueError):
                explorer_version(invalid)

    def test_brand_and_version_center_as_one_group_without_changing_baseline(self):
        measure=lambda text:dict(Script=172,Neko=133)[text]
        start,suffix,total=wordmark_positions(measure,version_width=104,gap=16)
        self.assertEqual(suffix,start+172)
        self.assertEqual(total,172+133+104+16)
        self.assertEqual(start+total/2,(618+1312)/2)

    def test_smaller_window_preserves_uniform_composition_across_dpi(self):
        self.assertEqual((WIDTH,HEIGHT),(472,267))
        for dpi,dimensions in [(96,(472,267)),(120,(590,334)),
                               (144,(708,401)),(192,(944,534))]:
            scale=composition_scale(dpi)
            self.assertEqual((round(DESIGN_WIDTH*scale),round(DESIGN_HEIGHT*scale)),
                             dimensions)
        scale=composition_scale(192,1280,720)
        self.assertLessEqual(round(DESIGN_WIDTH*scale),1240)
        self.assertLessEqual(round(DESIGN_HEIGHT*scale),680)

    def test_artwork_is_centered_without_changing_its_proportions(self):
        for width,height,bounds in [(789,699,MASCOT_BOUNDS),(256,256,MASCOT_BOUNDS),
                                    (1000,966,(0,0,256,256))]:
            x,y,fitted_width,fitted_height=contain_rect(width,height,bounds)
            self.assertAlmostEqual(fitted_width/fitted_height,width/height)
            self.assertGreaterEqual(x,bounds[0]);self.assertGreaterEqual(y,bounds[1])
            self.assertLessEqual(x+fitted_width,bounds[2]);self.assertLessEqual(y+fitted_height,bounds[3])
            self.assertAlmostEqual(x+fitted_width/2,(bounds[0]+bounds[2])/2)
            self.assertAlmostEqual(y+fitted_height/2,(bounds[1]+bounds[3])/2)

    def test_wordmark_center_is_shared_for_different_font_metrics(self):
        for widths in [(142,109),(171,135),(91,87)]:
            measure=lambda value:dict(Script=widths[0],Neko=widths[1])[value]
            prefix,suffix,total=wordmark_positions(measure)
            self.assertEqual(suffix,prefix+widths[0])
            self.assertEqual(prefix+total/2,(618+1312)/2)

    def test_rendered_color_runs_use_one_baseline_and_no_inserted_gap(self):
        import ctypes
        from ctypes import wintypes
        for scale in (1,1.5):
            splash=object.__new__(Splash);splash.scale=scale;splash.px=lambda value:round(value*scale)
            splash.g=Mock();splash.g.SelectObject.return_value=23;splash.g.SetTextAlign.return_value=0
            def extent(dc,value,count,pointer):
                ctypes.cast(pointer,ctypes.POINTER(wintypes.SIZE)).contents.cx=round(len(value)*10*scale)
                return 1
            splash.g.GetTextExtentPoint32W.side_effect=extent
            splash.wordmark(1)
            drawn=[call.args for call in splash.g.TextOutW.call_args_list]
            self.assertEqual(''.join(row[3] for row in drawn),'ScriptNeko')
            self.assertEqual({row[2] for row in drawn},{round(148*scale)})
            self.assertEqual(drawn[1][1]-drawn[0][1],round(60*scale))

    def test_minimize_and_close_are_distinct_functional_controls(self):
        splash=object.__new__(Splash);splash.scale=1;splash.ready=False;splash.error=False;splash.tray=None
        splash.u=Mock();splash.on_stop=Mock();splash.on_open=Mock();splash.hidden=False
        splash._proc(1,0x202,0,(40<<16)|1244)
        splash.u.ShowWindow.assert_called_once_with(1,6);splash.on_stop.assert_not_called()
        splash._proc(1,0x202,0,(40<<16)|1308)
        splash.on_stop.assert_called_once();splash.u.DestroyWindow.assert_not_called()
        self.assertEqual(control_at(1150,492,ready=True,tray=False),'stop')
        self.assertEqual(control_at(800,492,ready=True,tray=False),'open')
        self.assertIsNone(control_at(800,492,ready=False,tray=False))
        self.assertEqual(control_at(1150,492,error=True),'close-error')
        self.assertIsNone(control_at(1150,410,error=True))

    def test_scaled_mouse_coordinates_still_reach_native_close_control(self):
        for scale in (.5,.625,.75,1):
            splash=object.__new__(Splash);splash.scale=scale;splash.ready=False;splash.error=False;splash.tray=None
            splash.u=Mock();splash.on_stop=Mock();splash.on_open=Mock();splash.hidden=False
            splash._proc(1,0x202,0,(round(40*scale)<<16)|round(1308*scale))
            splash.on_stop.assert_called_once();splash.u.DestroyWindow.assert_not_called()

    def test_native_paint_validates_once_and_preserves_the_owned_frame(self):
        import ctypes as c
        class Paint(c.Structure):_fields_=[('dc',c.c_void_p)]
        splash=object.__new__(Splash);splash.PAINT=Paint;splash.u=Mock();splash.g=Mock()
        splash.frame=Mock(rgb_dc=19,width=WIDTH,height=HEIGHT);splash.frame.composite.return_value=23
        splash.u.UpdateLayeredWindow.return_value=True;splash.draw=Mock()
        original=splash.frame;splash.paint(5)
        self.assertIs(splash.frame,original)
        splash.u.BeginPaint.assert_called_once();splash.u.EndPaint.assert_called_once()
        splash.draw.assert_called_once_with(19);splash.u.UpdateLayeredWindow.assert_called_once()
        splash.u.InvalidateRect.assert_not_called()

    def test_svg_icon_provenance_and_all_seven_png_entries_match_assets(self):
        import hashlib,struct
        provenance=json.loads((ROOT/'tools/launcher_assets/PROVENANCE.json').read_text('utf8'))
        self.assertEqual(provenance['schema_version'],2)
        self.assertEqual(provenance['source'],'appearance/neko/logo.svg')
        self.assertEqual(provenance['display_source'],'appearance/neko/logo-transparent.svg')
        for field,expected in [('source','source_sha256'),('png','png_sha256'),('icon','icon_sha256')]:
            self.assertEqual(hashlib.sha256((ROOT/provenance[field]).read_bytes()).hexdigest(),provenance[expected])
        self.assertEqual(hashlib.sha256((ROOT/provenance['display_source']).read_bytes()).hexdigest(),provenance['display_source_sha256'])
        self.assertEqual(hashlib.sha256((ROOT/provenance['derivation']['source']).read_bytes()).hexdigest(),provenance['derivation']['source_sha256'])
        self.assertEqual(provenance['runtime_dependencies_added'],[])
        raw=(ROOT/'tools/launcher_assets/scriptneko.ico').read_bytes()
        self.assertEqual(struct.unpack_from('<HHH',raw),(0,1,7))
        for index,size in enumerate((16,24,32,48,64,128,256)):
            width,height,colors,reserved,planes,bits,length,offset=struct.unpack_from('<BBBBHHII',raw,6+16*index)
            self.assertEqual((width or 256,height or 256),(size,size))
            self.assertEqual((planes,bits),(1,32))
            image=raw[offset:offset+length];self.assertTrue(image.startswith(b'\x89PNG\r\n\x1a\n'))
            self.assertEqual(struct.unpack_from('>II',image,16),(size,size))

    def test_large_mascot_crops_only_empty_alpha_margins(self):
        from PIL import Image
        import hashlib
        metadata=json.loads((ROOT/'tools/launcher_assets/PROVENANCE.json').read_text('utf8'))['mascot']
        path=ROOT/metadata['png']
        with Image.open(path) as image:
            self.assertEqual(image.getbbox(),(0,0,*image.size))
            self.assertEqual(list(image.size),metadata['png_dimensions'])
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),metadata['png_sha256'])
        self.assertEqual((MASCOT_BOUNDS[0]+MASCOT_BOUNDS[2])/2,618/2)
        self.assertEqual((MASCOT_BOUNDS[1]+MASCOT_BOUNDS[3])/2,DESIGN_HEIGHT/2)

    @unittest.skipUnless(sys.platform=='win32','Windows native PNG decoder')
    def test_native_decoder_loads_original_png_and_closes_idempotently(self):
        canvas=NativeCanvas(ROOT/'tools/launcher_assets/scriptneko-mascot.png')
        self.assertTrue(canvas.logo)
        self.assertEqual(canvas.logo_size,(789,699))
        canvas.close();canvas.close()
        self.assertFalse(canvas.logo);self.assertFalse(canvas.token)


@unittest.skipUnless(sys.platform=='win32','Windows offscreen native graphics')
class NativeAlphaFrameTests(unittest.TestCase):
    @contextmanager
    def scene(self,dpi=96):
        import ctypes as c
        from ctypes import wintypes as w
        splash=Splash(ROOT/'tools/launcher_assets/scriptneko.ico',polish=True)
        splash.scale=composition_scale(dpi);splash.px=lambda value:round(value*splash.scale)
        splash.canvas=NativeCanvas(ROOT/'tools/launcher_assets/scriptneko-mascot.png');splash.icon=None
        g=splash.g;width,height=splash.px(DESIGN_WIDTH),splash.px(DESIGN_HEIGHT)
        reference=g.CreateCompatibleDC(None);pixels=c.c_void_p()
        g.CreateDIBSection.argtypes=[w.HDC,c.POINTER(NativeFrame.HEADER),w.UINT,c.POINTER(c.c_void_p),w.HANDLE,w.DWORD]
        g.CreateDIBSection.restype=w.HBITMAP
        header=NativeFrame.HEADER(c.sizeof(NativeFrame.HEADER),width,-height,1,32,0,width*height*4,0,0,0,0)
        bitmap=g.CreateDIBSection(reference,c.byref(header),0,c.byref(pixels),None,0)
        previous=g.SelectObject(reference,bitmap);frame=None
        try:
            frame=NativeFrame(splash,reference,width,height,52*splash.scale)
            splash.draw(frame.rgb_dc);g.GdiFlush();frame.composite()
            yield splash,frame
        finally:
            if frame:frame.close();frame.close()
            if splash.background:
                dc,bmp,old=splash.background;g.SelectObject(dc,old);g.DeleteObject(bmp);g.DeleteDC(dc)
            splash.canvas.close();g.SelectObject(reference,previous);g.DeleteObject(bitmap);g.DeleteDC(reference)

    def pixels(self,frame):
        import ctypes as c
        return c.string_at(frame.pixels,frame.width*frame.height*4)

    def test_soft_corners_are_premultiplied_and_interior_is_opaque_at_each_dpi(self):
        for dpi in (96,120,144,192):
            with self.subTest(dpi=dpi),self.scene(dpi)as(splash,frame):
                raw=self.pixels(frame);alpha=raw[3::4];width,height=frame.width,frame.height
                self.assertGreater(sum(0<a<255 for a in alpha),100)
                self.assertEqual((alpha[0],alpha[width-1],alpha[-width],alpha[-1]),(0,0,0,0))
                self.assertTrue(all(max(raw[i:i+3])<=a for i,a in zip(range(0,len(raw),4),alpha)))
                import math
                radius=math.ceil(52*splash.scale)
                for y in range(radius,height-radius):self.assertEqual(set(alpha[y*width:(y+1)*width]),{255})
                for y in range(radius):
                    edge=list(alpha[y*width:y*width+radius+2]);self.assertEqual(edge,sorted(edge))

    def test_refresh_keeps_text_opaque_preserves_colors_and_cached_edge_alpha(self):
        for dpi in (96,120,144,192):
            with self.subTest(dpi=dpi):self.assert_refresh(dpi)

    def assert_refresh(self,dpi):
        import ctypes as c
        from ctypes import wintypes as w
        with self.scene(dpi)as(splash,frame):
            first=self.pixels(frame);background=splash.background;g=splash.g
            splash.fail('Żółw · sprawdzanie znaków','Nowa treść zawiera polskie litery: ąćęłńóśźż.')
            splash.draw(frame.rgb_dc);g.GdiFlush();frame.composite();raw=self.pixels(frame)
            self.assertIs(splash.background,background)
            self.assertEqual(first[3::4],raw[3::4])
            left,top,right,bottom=frame.dynamic
            self.assertTrue(all(raw[(y*frame.width+x)*4+3]==255 for y in range(top,bottom)for x in range(left,right)))
            g.GetDIBits.argtypes=[w.HDC,w.HBITMAP,w.UINT,w.UINT,c.c_void_p,c.POINTER(NativeFrame.HEADER),w.UINT]
            g.GetDIBits.restype=c.c_int
            buffer=(c.c_ubyte*(frame.width*frame.height*4))()
            header=NativeFrame.HEADER(c.sizeof(NativeFrame.HEADER),frame.width,-frame.height,1,32,0,len(buffer),0,0,0,0)
            g.SelectObject(frame.rgb_dc,frame.rgb_previous)
            try:self.assertEqual(g.GetDIBits(frame.rgb_dc,frame.rgb_bitmap,0,frame.height,buffer,c.byref(header),0),frame.height)
            finally:g.SelectObject(frame.rgb_dc,frame.rgb_bitmap)
            source=bytes(buffer)
            # RGB matches the opaque GDI source exactly even at glyph pixels;
            # their original GDI alpha bytes are deliberately not trusted.
            for y in range(top,bottom):
                start,end=(y*frame.width+left)*4,(y*frame.width+right)*4
                self.assertEqual(raw[start:end:4],source[start:end:4])
                self.assertEqual(raw[start+1:end:4],source[start+1:end:4])
                self.assertEqual(raw[start+2:end:4],source[start+2:end:4])

    def test_repeated_cached_frames_do_not_leak_gdi_handles(self):
        import ctypes as c
        from ctypes import wintypes as w
        api=c.WinDLL('user32');kernel=c.WinDLL('kernel32')
        kernel.GetCurrentProcess.argtypes=[];kernel.GetCurrentProcess.restype=w.HANDLE
        api.GetGuiResources.argtypes=[w.HANDLE,w.DWORD];api.GetGuiResources.restype=w.DWORD
        process=kernel.GetCurrentProcess();before=api.GetGuiResources(process,0)
        with self.scene()as(splash,frame):
            baseline=api.GetGuiResources(process,0)
            for _ in range(80):splash.draw(frame.rgb_dc);splash.g.GdiFlush();frame.composite()
            self.assertEqual(api.GetGuiResources(process,0),baseline)
        self.assertEqual(api.GetGuiResources(process,0),before)


if __name__=='__main__':unittest.main()
