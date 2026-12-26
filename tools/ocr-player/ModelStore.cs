// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Threading;

// Roslyn is invoked directly without an SDK project. Request Windows TLS
// defaults for GitHub instead of the legacy .NET Framework 4.0 defaults.
[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.7.2")]

namespace ScriptNeko.Ocr
{
    // Unmodified Apache-2.0 models, https://github.com/tesseract-ocr/tessdata_fast
    // Only the explicit actions in the language picker may install files. Neither
    // patches nor recordings provide a URL, a filename, an argument or a hash.
    internal sealed class ModelStore
    {
        private const string Source="https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/"+
            "87416418657359cb625c412a48b6e1d6d41c29bd/";
        internal readonly string Code;
        internal readonly int Length;
        private readonly string digest;
        internal string FileName { get { return Code+".traineddata"; } }

        private ModelStore(string code,int length,string sha256)
        {
            Code=code;
            Length=length;
            digest=sha256;
        }

        internal static readonly IList<ModelStore> Catalog=Array.AsReadOnly(new[] {
            new ModelStore("jpn", 2471260, "1F5DE9236D2E85F5FDF4B3C500F2D4926F8D9449F28F5394472D9E8D83B91B4D"),
            new ModelStore("jpn_vert", 3037480, "BF1E2640954691797E2DC14F38533E601B59EE37958698AE0F0B81DC6F09C71B"),
            new ModelStore("chi_sim", 2469156, "A5FCB6F0DB1E1D6D8522F39DB4E848F05984669172E584E8D76B6B3141E1F730"),
            new ModelStore("chi_sim_vert", 1927902, "20590DE84725BAB69CDE93BD6E8ED360A13CC5421A7E7364DDEB93E9AF53D6DA"),
            new ModelStore("chi_tra", 2366642, "529C5B5797D64B126065CD55F2BB4C7FD7B15790798091B1FF259941A829330B"),
            new ModelStore("chi_tra_vert", 1824756, "1DF02A4B210E5C217B783819538B63E9DFE6904E2B5E53B62664F1B9F7A989D0"),
            new ModelStore("kor", 1677415, "6B85E11D9BBF07863B97B3523B1B112844C43E713DF8B66418A081FD1060B3B2"),
            new ModelStore("kor_vert", 1113715, "C28F19DEE36927BABA5215FB793A3C00FFF3EF2CFBCAA100122401D8F4374869"),
            new ModelStore("eng", 4113088, "7D4322BD2A7749724879683FC3912CB542F19906C83BCC1A52132556427170B2"),
            new ModelStore("pol", 4765518, "C4476CDBC0E33D898D32345122B7BE1CBF85ACE15F920F06C7714756E1EF79B2"),
            new ModelStore("spa", 2294433, "6F2E04D02774A18F01BED44B1111F2CD7F3BA7AC9DC4373CD3F898A40EA6B464"),
            new ModelStore("fra", 1130365, "CED037562E8C80C13122DECE28DD477D399AF80911A28791A66A63AC1E3445CA"),
            new ModelStore("deu", 1525436, "19D219BBB6672C869D20A9636C6816A81EB9A71796CB93EBE0CB1530E2CDB22D"),
            new ModelStore("ita", 2701314, "B8F89E1E785118DAC4D51AE042C029A64EDB5C3EE42EF73027A6D412748D8827"),
            new ModelStore("por", 1982756, "C4932B937207A9514B7514D518B931A99938C02A28A5A5A553F8599ED58B7DEB"),
            new ModelStore("rus", 3861738, "E16E5E036CCE1D9EC2B00063CF8B54472625B9E14D893A169E2B0DEDEB4DF225"),
            new ModelStore("ukr", 3825102, "D59E53E2BDED32F4445F124B4B00240FCAC7E8044C003AB822CCB94F0B3DB59B"),
            new ModelStore("tur", 4550554, "7393381111E1152420FC4092CB44EEF4237580D21B92BF30D7D221AAD192C6B7"),
            new ModelStore("ind", 1122661, "69786901DA87AB8766C1EA7FBB10B28F2110C14DA3F6C8F2735DF131FBA95D88"),
            new ModelStore("vie", 531275, "79DF64CAF7BCFB2A27DF5042ECB6121E196EADA34DA774956995747636D5BFA1"),
            new ModelStore("tha", 1072600, "294227CC2D1292B0ACB28D61D4115C88252B96D466CA90B417CF4CF0C67BF07C"),
            new ModelStore("ara", 1432056, "E3206D3DC87FD50C24A0FB9F01838615911D25168F4E64415244B67D2BB3E729"),
            new ModelStore("ces", 3795684, "934BCAF97EF3348413263331131C9FA7F55F30DB333C711929C124FB635F7E1B"),
            new ModelStore("hun", 5296273, "35067E7CFE102DCDC953F9A758FDFAA6296B17A1EE6D874EE780FA306430B9FB"),
            new ModelStore("nld", 6050296, "CED0E5E046A84C908A6AA7ACCBEF9A232C4A5D9A8276691B81C6EE64D02963F6"),
        });

        internal static ModelStore Find(string code)
        {
            foreach (var model in Catalog)
                if (model.Code==code) return model;
            return null;
        }

        // Keep each model in a separate directory. Tesseract must never see a
        // user-supplied configuration file or an unverified sibling language.
        internal string Folder(string root)
        {
            return Path.Combine(root,"Models",Code+"-"+digest);
        }

        private static void CheckDirectory(string path,bool create)
        {
            var parent=Path.GetDirectoryName(path);
            if (!String.IsNullOrEmpty(parent)) CheckDirectory(parent,create);
            if (create && !Directory.Exists(path)) Directory.CreateDirectory(path);
            PlaybackStore.CheckPath(path);
        }

        private string Target(string root,bool create)
        {
            string folder=Folder(root);
            CheckDirectory(folder,create);
            foreach (string entry in Directory.EnumerateFileSystemEntries(folder))
            {
                if (Path.GetFileName(entry)!=FileName || !File.Exists(entry))
                    throw new IOException("Unexpected file in the language folder.");
                PlaybackStore.CheckPath(entry);
            }
            return Path.Combine(folder,FileName);
        }

        private void Verify(Stream stream)
        {
            if (stream.Length==Length)
                using (var sha=SHA256.Create())
                    if (BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","")==digest) return;
            throw new InvalidDataException("This file is not the expected version of "+FileName+".");
        }

        // The caller keeps this handle open until the OCR process exits.
        internal FileStream OpenVerified(string root)
        {
            var file=File.OpenRead(Target(root,false));
            try { Verify(file); return file; }
            catch { file.Dispose(); throw; }
        }

        internal bool Installed(string root)
        {
            try
            {
                if (!File.Exists(Path.Combine(Folder(root),FileName))) return false;
                using (OpenVerified(root)) return true;
            }
            catch (Exception ex) when (PlaybackStore.Unavailable(ex)) { return false; }
        }

        internal void Import(string root,string path,CancellationToken cancel)
        {
            cancel.ThrowIfCancellationRequested();
            PlaybackStore.CheckPath(path);
            using (var file=File.OpenRead(path))
            {
                if (file.Length!=Length) throw new InvalidDataException();
                Install(root,file,cancel);
            }
        }

        internal void Download(string root,CancellationToken cancel)
        {
            cancel.ThrowIfCancellationRequested();
            var request=WebRequest.CreateHttp(Source+FileName);
            request.AllowAutoRedirect=false;
            request.Timeout=20000;
            request.ReadWriteTimeout=12000;
            request.CachePolicy=new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
            using (cancel.Register(request.Abort))
            using (var response=(HttpWebResponse)request.GetResponse())
            {
                if (response.StatusCode!=HttpStatusCode.OK ||
                    (response.ContentLength>=0 && response.ContentLength!=Length))
                    throw new InvalidDataException();
                using (var stream=response.GetResponseStream()) Install(root,stream,cancel);
            }
        }

        private void Install(string root,Stream input,CancellationToken cancel)
        {
            // The largest permitted input is a single catalog entry (~6 MB).
            // Verify before writing anything, including an offline import.
            var bytes=new byte[Length];
            int offset=0;
            while (offset<Length)
            {
                cancel.ThrowIfCancellationRequested();
                int count=input.Read(bytes,offset,Length-offset);
                if (count==0) throw new InvalidDataException();
                offset+=count;
            }
            if (input.ReadByte()!=-1) throw new InvalidDataException();
            using (var copy=new MemoryStream(bytes,false)) Verify(copy);
            cancel.ThrowIfCancellationRequested();

            string target=Target(root,true);
            if (Installed(root)) return;
            // Keep provisional files outside the directory passed to Tesseract.
            string temp=Path.Combine(root,"Models",Guid.NewGuid().ToString("N")+".tmp");
            bool created=false;
            try
            {
                using (var file=new FileStream(temp,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                {
                    created=true;
                    file.Write(bytes,0,bytes.Length);
                }
                cancel.ThrowIfCancellationRequested();
                if (File.Exists(target)) File.Replace(temp,target,null);
                else File.Move(temp,target);
                created=false;
                using (OpenVerified(root)) { }
            }
            finally
            {
                if (created) File.Delete(temp);
            }
        }
    }
}
