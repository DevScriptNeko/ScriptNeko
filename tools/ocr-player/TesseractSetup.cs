// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

namespace ScriptNeko.Ocr
{
    // Data preparation only. A separate, explicit user confirmation is required to launch.
    internal sealed class TesseractSetup : IDisposable
    {
        // GitHub release asset 488782593. SHA-256 also pinned in microsoft/winget-pkgs
        // 3c56bb363c7700349f1d7afc4ffb26c24d5f061a, tesseract-ocr.tesseract 5.5.3 x64.
        private const string Name="tesseract-ocr-w64-setup-5.5.3.20260724.exe";
        private const string Source="https://github.com/tesseract-ocr/tesseract/releases/download/5.5.3/"+Name;
        private const string Asset="https://release-assets.githubusercontent.com/github-production-release-asset/22887094/f3dcad95-7c41-41cb-aa4a-5918f7e10778";
        private const string Digest="BEE9E3434BD94FD65387D9BE28CD467A41F61B1275383B55B0F59A1331270AE4";
        private const int Length=26573224;
        private static readonly byte[] Zone=Encoding.ASCII.GetBytes("[ZoneTransfer]\r\nZoneId=3\r\n");
        private readonly string folder;
        private SafeFileHandle directory;
        private FileIdentity identity;
        internal string FileName { get; }

        internal static Task<TesseractSetup> PrepareAsync(string localPath,CancellationToken token)
        {
            return PrepareInFolderAsync(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                localPath,token);
        }

        // Test harnesses supply an isolated local application data root.
        internal static Task<TesseractSetup> PrepareInFolderAsync(string localAppData,string localPath,CancellationToken token)
        {
            return Task.Run(() => {
                token.ThrowIfCancellationRequested();
                CheckPath(localAppData,true);
                byte[] bytes;
                if (localPath==null) bytes=Download(token);
                else
                {
                    CheckPath(localPath,false);
                    using (var file=File.OpenRead(localPath))
                    {
                        if (file.Length!=Length) throw new InvalidDataException();
                        bytes=ReadVerified(file,token);
                    }
                }
                token.ThrowIfCancellationRequested();
                var setup=new TesseractSetup(localAppData);
                try
                {
                    setup.Save(bytes,token);
                    token.ThrowIfCancellationRequested();
                    return setup;
                }
                catch { setup.Dispose(); throw; }
            },token);
        }

        private static byte[] ReadVerified(Stream input,CancellationToken token)
        {
            // Fixed upper bound. Never write unverified content to disk.
            byte[] data=new byte[Length];
            for (int offset=0;offset<data.Length;)
            {
                token.ThrowIfCancellationRequested();
                int n=input.Read(data,offset,Math.Min(65536,data.Length-offset));
                if (n==0) throw new InvalidDataException();
                offset+=n;
            }
            token.ThrowIfCancellationRequested();
            if (input.ReadByte()!=-1) throw new InvalidDataException();
            using (var copy=new MemoryStream(data,false)) Verify(copy);
            return data;
        }

        private static void Verify(Stream file)
        {
            if (file.Length==Length)
                using (var sha=SHA256.Create())
                    if (BitConverter.ToString(sha.ComputeHash(file)).Replace("-","")==Digest) return;
            throw new InvalidDataException("This is not the expected Tesseract 5.5.3 installer.");
        }

        private static byte[] Download(CancellationToken token)
        {
            using (var timeout=CancellationTokenSource.CreateLinkedTokenSource(token))
            {
                timeout.CancelAfter(TimeSpan.FromMinutes(2));
                try
                {
                    string url=Source;
                    for (int hop=0;hop<=1;hop++)
                    {
                        timeout.Token.ThrowIfCancellationRequested();
                        var request=WebRequest.CreateHttp(url);
                        request.AllowAutoRedirect=false;
                        request.Timeout=30000;
                        request.ReadWriteTimeout=30000;
                        request.CachePolicy=new System.Net.Cache.RequestCachePolicy(
                            System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
                        request.UseDefaultCredentials=false;
                        request.AutomaticDecompression=DecompressionMethods.None;
                        using (timeout.Token.Register(request.Abort))
                        using (var response=(HttpWebResponse)request.GetResponse())
                        {
                            if (hop==0 && response.StatusCode==HttpStatusCode.Found)
                            {
                                url=response.Headers[HttpResponseHeader.Location];
                                if (!AllowedAsset(url)) throw new InvalidDataException();
                                continue;
                            }
                            if (hop!=1 || response.StatusCode!=HttpStatusCode.OK || response.ContentLength!=Length ||
                                !String.IsNullOrEmpty(response.ContentEncoding)) throw new InvalidDataException();
                            using (var stream=response.GetResponseStream()) return ReadVerified(stream,timeout.Token);
                        }
                    }
                    throw new InvalidDataException();
                }
                catch (Exception ex) when (timeout.IsCancellationRequested)
                {
                    token.ThrowIfCancellationRequested();
                    throw new TimeoutException("Tesseract download timed out.",ex);
                }
            }
        }

        private static bool AllowedAsset(string url)
        {
            // The release URL is fixed. Only GitHub's short-lived signed query may vary.
            return url!=null && url.StartsWith(Asset+"?",StringComparison.Ordinal)
                && Uri.TryCreate(url,UriKind.Absolute,out var uri) && uri.Fragment.Length==0
                && uri.GetLeftPart(UriPartial.Path)==Asset;
        }

        private static void CheckPath(string path,bool directory)
        {
            if (String.IsNullOrEmpty(path) || path.Length<3 || path[1]!=':' || path[2]!='\\'
                || path.IndexOf(':',2)>=0 || Path.GetFullPath(path)!=path
                || new DriveInfo(path.Substring(0,3)).DriveType!=DriveType.Fixed)
                throw new IOException("Choose a local path.");
            CheckComponents(path,directory);
        }

        private static void CheckComponents(string path,bool directory)
        {
            // Validate parents first so a junction is rejected before resolving its children.
            string parent=Path.GetDirectoryName(path);
            if (parent!=null) CheckComponents(parent,true);
            var a=File.GetAttributes(path);
            if ((a&(FileAttributes.ReparsePoint|FileAttributes.Device))!=0 ||
                ((a&FileAttributes.Directory)!=0)!=directory) throw new IOException("Unsafe local path.");
        }

        private TesseractSetup(string root)
        {
            foreach (var child in new[]{"ScriptNeko","OCR"})
            {
                root=Path.Combine(root,child);
                Directory.CreateDirectory(root);
                CheckPath(root,true);
            }
            folder=Path.Combine(root,"setup-"+Guid.NewGuid().ToString("N"));
            FileName=Path.Combine(folder,Name);
            if (!CreateDirectoryW(folder,IntPtr.Zero)) throw new IOException("Cannot create the setup folder.");
            // Hold the newly created directory without delete sharing for the transfer and launch.
            directory=CreateFileW(folder,Delete|ReadAttributes,FileShare.ReadWrite,IntPtr.Zero,
                FileMode.Open,OpenReparse|BackupSemantics,IntPtr.Zero);
            try
            {
                if (directory.IsInvalid || !GetFileInformationByHandle(directory,out var info)
                    || (info.Attributes&FileAttributes.ReparsePoint)!=0) throw new IOException("Unsafe setup folder.");
                CheckPath(folder,true);
            }
            catch { directory.Dispose(); throw; }
        }

        private void Save(byte[] data,CancellationToken token)
        {
            CheckPath(folder,true);
            using (var h=CreateFileW(FileName,Read|Write|Delete,FileShare.None,
                IntPtr.Zero,FileMode.CreateNew,OpenReparse,IntPtr.Zero))
            {
                if (h.IsInvalid) throw new IOException("Cannot create the installer.");
                using (var file=new FileStream(h,FileAccess.ReadWrite))
                {
                    try
                    {
                        identity=Identify(h);
                        ZoneStream(true);
                        for (int offset=0;offset<data.Length;offset+=65536)
                        {
                            token.ThrowIfCancellationRequested();
                            file.Write(data,offset,Math.Min(65536,data.Length-offset));
                        }
                        file.Flush(true);
                    }
                    catch { RemoveOnClose(h); throw; }
                }
            }
            using (OpenVerified()) { }
        }

        // .NET Framework path parsing rejects alternate streams, use Win32 for the fixed ADS.
        private void ZoneStream(bool write)
        {
            using (var h=CreateFileW(FileName+":Zone.Identifier",write?Write:Read,
                FileShare.ReadWrite|FileShare.Delete,IntPtr.Zero,write?FileMode.CreateNew:FileMode.Open,
                OpenReparse,IntPtr.Zero))
            {
                if (h.IsInvalid) throw new IOException("Cannot verify the Internet zone.");
                using (var stream=new FileStream(h,write?FileAccess.Write:FileAccess.Read))
                {
                    if (write) { stream.Write(Zone,0,Zone.Length); stream.Flush(true); }
                    else
                    {
                        foreach (var b in Zone)
                            if (stream.ReadByte()!=b) throw new InvalidDataException();
                        if (stream.ReadByte()!=-1) throw new InvalidDataException();
                    }
                }
            }
        }

        private static FileIdentity Identify(SafeFileHandle h)
        {
            if (!GetFileInformationByHandle(h,out var info) || info.Links!=1 ||
                (info.Attributes&(FileAttributes.ReparsePoint|FileAttributes.Directory))!=0)
                throw new IOException("Unsafe installer file.");
            return info;
        }

        private FileStream CheckedFile(bool cleanup)
        {
            CheckPath(FileName,false);
            var h=CreateFileW(FileName,Read|(cleanup?Delete:0),FileShare.Read,
                IntPtr.Zero,FileMode.Open,OpenReparse,IntPtr.Zero);
            if (h.IsInvalid) { h.Dispose(); throw new IOException("Installer unavailable."); }
            try
            {
                var info=Identify(h);
                if (info.Volume!=identity.Volume || info.High!=identity.High || info.Low!=identity.Low ||
                    info.Created!=identity.Created) throw new IOException("Installer replaced.");
                return new FileStream(h,FileAccess.Read);
            }
            catch { h.Dispose(); throw; }
        }

        // Keep this stream open through Process.Start and WaitForExit.
        internal FileStream OpenVerified()
        {
            lock (directory)
            {
                if (directory.IsClosed) throw new ObjectDisposedException("TesseractSetup");
                CheckPath(folder,true);
                foreach (string entry in Directory.EnumerateFileSystemEntries(folder))
                    if (entry!=FileName) throw new IOException("Unexpected file in setup folder.");
                var file=CheckedFile(false);
                try { Verify(file); file.Position=0; ZoneStream(false); return file; }
                catch { file.Dispose(); throw; }
            }
        }

        public void Dispose()
        {
            lock (directory)
            {
                if (directory.IsClosed) return;
                try
                {
                    using (var file=CheckedFile(true))
                    {
                        Verify(file);
                        RemoveOnClose(file.SafeFileHandle);
                    }
                }
                catch (Exception ex) when (ex is IOException || ex is InvalidDataException ||
                    ex is UnauthorizedAccessException || ex is System.Security.SecurityException ||
                    ex is CryptographicException) { }
                finally
                {
                    // Windows refuses to remove a non-empty directory. No path-based recursive delete.
                    RemoveOnClose(directory);
                    directory.Dispose();
                }
            }
        }

        // Delete through the validated handle, never through an untrusted replacement path.
        private static void RemoveOnClose(SafeFileHandle h)
        {
            byte remove=1;
            SetFileInformationByHandle(h,4,ref remove,1); // FileDispositionInfo
        }

        private const uint Read=0x80000000,Write=0x40000000,Delete=0x10000,ReadAttributes=0x80,
            OpenReparse=0x00200000,BackupSemantics=0x02000000;

        [StructLayout(LayoutKind.Sequential,Pack=4)]
        private struct FileIdentity
        {
            internal FileAttributes Attributes;
            internal long Created,Accessed,Written;
            internal uint Volume,LengthHigh,LengthLow,Links,High,Low;
        }

        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        private static extern bool CreateDirectoryW(string path,IntPtr security);
        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        private static extern SafeFileHandle CreateFileW(string path,uint access,FileShare sharing,
            IntPtr security,FileMode mode,uint flags,IntPtr template);
        [DllImport("kernel32.dll")]
        private static extern bool GetFileInformationByHandle(SafeFileHandle handle,out FileIdentity identity);
        [DllImport("kernel32.dll")]
        private static extern bool SetFileInformationByHandle(SafeFileHandle handle,int type,ref byte info,uint length);
    }
}
