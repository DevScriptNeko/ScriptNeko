// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
using System.Drawing;
using System.Threading.Tasks;
using System.Windows.Forms;
namespace ScriptNeko.Ocr
{
    internal static class LiveReaderTest
    {
        private static void Verify(bool value) { if (!value) throw new Exception("Invalid OCR stream"); }

        [STAThread] public static void Main()
        {
            using (var stream=new MemoryStream())
            {
                var name=Key.Utf8.GetBytes("明朝 UI");
                stream.Write(new byte[]{22,80,34,90,(byte)name.Length},0,5);
                stream.Write(name,0,name.Length);
                stream.WriteByte(3);
                stream.Position=0;
                Verify(LiveReader.StyleFrame(LiveReader.ReadStyle(stream))=="S22\t80\t34\t90\t明朝 UI");
                Verify(stream.ReadByte()==3);
                stream.Position=0;
                stream.SetLength(6);
                try { LiveReader.ReadStyle(stream); Verify(false); } catch (EndOfStreamException) {}
            }
            foreach (byte value in new byte[]{9,33,255})
                using (var stream=new MemoryStream(new byte[]{value,100,34,95,1,65}))
                    try { LiveReader.ReadStyle(stream); Verify(false); } catch (InvalidDataException) {}
            var box=new Rectangle(Screen.PrimaryScreen.Bounds.Location,new Size(180,60));
            string[] frames={" あ\nい","あ い","あ い","noise","B","B","B","","","B","B","あ い","あ い"};
            using (var buffer=new MemoryStream())
            {
                int i=0;
                Verify(LiveReader.Pump(box,()=>true,()=>true,r=>Task.FromResult(frames[i++]),
                    buffer,ms=>i>=frames.Length && ms>0)==0);
                Verify(Key.Utf8.GetString(buffer.ToArray())=="A\nTあ い\nTB\nTB\nTあ い\n");
                buffer.SetLength(0);
                int active=0, calls=0;
                Verify(LiveReader.Pump(box,()=>true,()=>++active!=4 && active!=5,
                    r=>{ calls++; return Task.FromResult("A"); },buffer,ms=>calls==4 && ms>0)==0);
                Verify(Key.Utf8.GetString(buffer.ToArray())=="A\nP\nA\nTA\n");
                buffer.SetLength(0);
                i=0;
                Verify(LiveReader.Pump(box,()=>++i<4,()=>true,r=>Task.FromResult("stale"),buffer,ms=>false)==5);
                Verify(Key.Utf8.GetString(buffer.ToArray())=="A\n");
                buffer.SetLength(0);
                Verify(LiveReader.Pump(box,()=>true,()=>false,r=>{throw new Exception("Captured while hidden");},
                    buffer,ms=>ms>0)==0);
                Verify(Key.Utf8.GetString(buffer.ToArray())=="P\n");
                Verify(LiveReader.Pump(Rectangle.Empty,()=>true,()=>true,null,buffer,ms=>false)==5);
                buffer.SetLength(0);
                var menu=new Rectangle(box.X,box.Y+65,180,60);
                var boxes=new System.Collections.Generic.List<Rectangle>{box,menu};
                var readings=new[]{"Text","Text","","","Choice","Choice","","","More","More"};
                var visited=new System.Collections.Generic.List<Rectangle>();
                i=0;
                Verify(LiveReader.Pump(box,()=>true,()=>true,b=>{
                    Verify(i>=4 && i<8 ? b==menu : b==box);
                    return Task.FromResult(readings[i++]);
                },buffer,ms=>ms>0 && i>=readings.Length,boxes,b=>true,visited.Add)==0);
                var data=Key.Utf8.GetString(buffer.ToArray());
                Verify(visited.Count==2 && visited[0]==menu && visited[1]==box);
                Verify(data.StartsWith("A\nTText\nL") && data.Contains("\nTChoice\nL") && data.EndsWith("\nTMore\n"));
                int cycle=0;
                Verify(LiveReader.Pump(box,()=>true,()=>true,b=>{
                    Verify(b==box);
                    return Task.FromResult("");
                },buffer,ms=>ms>0 && ++cycle>=9,boxes,b=>b!=menu,b=>{throw new Exception("Covered");})==0);
                Console.WriteLine("Shared overlay switches dialogue -> choice -> dialogue and ignores a covered choice.");
                Console.WriteLine("Continuous OCR: stable pairs, repeats, transient text, confirmed blank, focus, stale window and cancellation passed.");
            }
        }
    }
}
