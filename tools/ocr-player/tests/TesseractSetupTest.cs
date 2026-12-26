// SPDX-License-Identifier: GPL-3.0-only
// Build with -Test TesseractSetupTest. Offline by default. Optional arguments:
// local NTFS scratch parent, verified installer, --download for an explicit real transfer.
// The test never starts any installer or changes the real settings directory.
using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;

namespace ScriptNeko.Ocr
{
    internal static class TesseractSetupTest
    {
        private const int Size=26573224;
        private static readonly CancellationToken None=CancellationToken.None;

        private static void Check(bool state,string why)
        {
            if (!state) throw new Exception(why);
        }

        private static void Reject<T>(Action action) where T:Exception
        {
            try { action(); } catch (T) { return; }
            throw new Exception("Expected "+typeof(T).Name);
        }

        private static TesseractSetup Prepare(string root,string local,CancellationToken token)
        {
            return TesseractSetup.PrepareInFolderAsync(root,local,token).GetAwaiter().GetResult();
        }

        private static void Redirects()
        {
            var method=typeof(TesseractSetup).GetMethod("AllowedAsset",BindingFlags.NonPublic|BindingFlags.Static);
            Func<string,bool> ok=url=>(bool)method.Invoke(null,new object[]{url});
            const string asset="https://release-assets.githubusercontent.com/github-production-release-asset/22887094/f3dcad95-7c41-41cb-aa4a-5918f7e10778";
            Check(ok(asset+"?signed=1"),"GitHub asset was refused");
            foreach (var bad in new[]{null,"",asset,asset+"?a#fragment",asset+"/other?x",
                asset.Replace("https://","http://")+"?x",asset.Replace(".com/",".com.evil.example/")+"?x",
                asset.Replace(".com/",".com@evil.example/")+"?x",asset.Replace("22887094","123")+"?x",
                asset.Replace(".com/",".com:444/")+"?x","file:///c:/fake.exe"})
                Check(!ok(bad),"Untrusted redirect accepted");
            Console.WriteLine("PASS exact redirect and 11 rejected alternatives");
        }

        private sealed class CancelRead : MemoryStream
        {
            private readonly CancellationTokenSource source;
            public CancelRead(CancellationTokenSource cancel):base(new byte[131072]) { source=cancel; }
            public override int Read(byte[] data,int offset,int length)
            {
                int n=base.Read(data,offset,length);
                source.Cancel();
                return n;
            }
        }

        private static void Streaming()
        {
            var method=typeof(TesseractSetup).GetMethod("ReadVerified",BindingFlags.NonPublic|BindingFlags.Static);
            var read=(Func<Stream,CancellationToken,byte[]>)Delegate.CreateDelegate(
                typeof(Func<Stream,CancellationToken,byte[]>),method);
            using (var cancel=new CancellationTokenSource())
            using (var stream=new CancelRead(cancel))
            {
                Reject<OperationCanceledException>(()=>read(stream,cancel.Token));
                Check(stream.Position==65536,"Cancellation failed to stop an in-progress read");
            }
            using (var stream=new MemoryStream(new byte[Size+2],false))
            {
                Reject<InvalidDataException>(()=>read(stream,None));
                Check(stream.Position==Size+1,"An oversized stream was not bounded");
            }
            Console.WriteLine("PASS cancellation during transfer and oversized stream");
        }

        private static void InvalidInput(string root)
        {
            string fake=Path.Combine(root,"fake.exe");
            using (var file=new FileStream(fake,FileMode.CreateNew,FileAccess.Write))
                file.Write(new byte[]{77,90,0,1},0,4);
            using (var cancel=new CancellationTokenSource())
            {
                cancel.Cancel();
                Reject<OperationCanceledException>(()=>Prepare(root,null,cancel.Token));
                Reject<OperationCanceledException>(()=>Prepare(root,fake,cancel.Token));
            }
            Reject<IOException>(()=>Prepare(root,"relative.exe",None));
            Reject<IOException>(()=>Prepare(root,@"\\server\share\file.exe",None));
            Reject<IOException>(()=>Prepare(root,fake+":hidden",None));
            Reject<IOException>(()=>Prepare(root,root,None));
            Reject<IOException>(()=>Prepare(Path.Combine(root,".."),fake,None));
            Reject<InvalidDataException>(()=>Prepare(root,fake,None));
            using (var file=File.OpenWrite(fake)) file.SetLength(Size+1);
            Reject<InvalidDataException>(()=>Prepare(root,fake,None));
            using (var file=File.OpenWrite(fake)) file.SetLength(Size);
            Reject<InvalidDataException>(()=>Prepare(root,fake,None));
            Check(new FileInfo(fake).Length==Size && !Directory.Exists(Path.Combine(root,"ScriptNeko")),
                "An invalid input was changed or staged");
            File.Delete(fake);
            Console.WriteLine("PASS cancellation before local and network reads, unsafe paths, short/long/wrong digest");
        }

        private static void Success(string root,string local)
        {
            string path,folder;
            var setup=Prepare(root,local,None);
            using (setup)
            {
                path=setup.FileName;
                folder=Path.GetDirectoryName(path);
                Check(Path.GetDirectoryName(folder)==Path.Combine(root,"ScriptNeko","OCR") &&
                    Directory.GetFileSystemEntries(folder).Length==1,"Unexpected staging path");
                using (var file=setup.OpenVerified())
                {
                    Check(file.CanRead && !file.CanWrite && file.Length==Size && file.Position==0,
                        "Wrong installer handle");
                    Reject<IOException>(()=>File.Open(path,FileMode.Open,FileAccess.Write,FileShare.ReadWrite).Dispose());
                    Reject<IOException>(()=>File.Delete(path));
                    Reject<IOException>(()=>File.Move(path,path+".replaced"));
                }
            }
            setup.Dispose();
            Reject<ObjectDisposedException>(()=>setup.OpenVerified().Dispose());
            Check(!File.Exists(path) && !Directory.Exists(folder),"Cleanup left an installer behind");
            if (local!=null) Check(new FileInfo(local).Length==Size,"Offline source changed");
            Console.WriteLine("PASS "+(local==null?"download":"offline")+
                ", verified bytes and zone, locked writes/delete/rename and clean disposal");
        }

        [DllImport("kernel32.dll",CharSet=CharSet.Unicode,ExactSpelling=true)]
        private static extern bool DeleteFileW(string path);

        private static void Tampering(string root,string source)
        {
            string path,folder,sibling;
            using (var setup=Prepare(root,source,None))
            {
                path=setup.FileName;
                Check(DeleteFileW(path+":Zone.Identifier"),"No Internet zone marker");
                Reject<IOException>(()=>setup.OpenVerified().Dispose());
            }
            Check(!File.Exists(path),"Own file without Internet zone left behind");
            Console.WriteLine("PASS missing Internet zone refused");
            using (var setup=Prepare(root,source,None))
            {
                path=setup.FileName;
                folder=Path.GetDirectoryName(path);
                sibling=Path.Combine(folder,"unrelated.txt");
                File.WriteAllText(sibling,"keep");
                Reject<IOException>(()=>setup.OpenVerified().Dispose());
            }
            Check(!File.Exists(path) && File.ReadAllText(sibling)=="keep","Unexpected sibling was removed");
            File.Delete(sibling);
            Directory.Delete(folder);

            using (var setup=Prepare(root,source,None))
            {
                path=setup.FileName;
                folder=Path.GetDirectoryName(path);
                using (var stream=File.OpenWrite(path)) stream.WriteByte(0);
                Reject<InvalidDataException>(()=>setup.OpenVerified().Dispose());
            }
            Check(File.Exists(path),"A modified file was removed");
            File.Delete(path);
            Directory.Delete(folder);

            using (var setup=Prepare(root,source,None))
            {
                path=setup.FileName;
                folder=Path.GetDirectoryName(path);
                File.Move(path,path+".first");
                File.Copy(source,path);
                File.Delete(path+".first");
                Reject<IOException>(()=>setup.OpenVerified().Dispose());
            }
            Check(File.Exists(path),"Replacement was removed");
            File.Delete(path);
            Directory.Delete(folder);
            Console.WriteLine("PASS foreign sibling, tampering and byte-identical file replacement refused, untrusted files preserved by Dispose");
        }

        public static void Main(string[] args)
        {
            if (args.Length>3 || (args.Length==3 && args[2]!="--download")) throw new ArgumentException();
            Redirects();
            Streaming();
            string scratch=args.Length>0?args[0]:Path.GetTempPath();
            string root=Path.Combine(scratch,"sn-setup-test-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            InvalidInput(root);
            if (args.Length>=2)
            {
                Success(root,args[1]);
                Tampering(root,args[1]);
                if (args.Length==3) Success(root,null);
                Directory.Delete(Path.Combine(root,"ScriptNeko","OCR"));
                Directory.Delete(Path.Combine(root,"ScriptNeko"));
            }
            Directory.Delete(root);
            Console.WriteLine("PASS isolated test data removed, no installer launched");
        }
    }
}
