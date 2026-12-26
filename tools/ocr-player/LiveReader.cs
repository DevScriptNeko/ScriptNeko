// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;
using System.Collections.Generic;
using System.Windows.Forms;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;

namespace ScriptNeko.Ocr
{
    // Private child of the local editor. No recording, socket, or caption here.
    // The target always comes from a new interactive selection, never argv.
    internal static class LiveReader
    {
        [DllImport("kernel32.dll")] private static extern IntPtr GetStdHandle(int id);
        [DllImport("kernel32.dll")] private static extern uint GetFileType(IntPtr h);
        internal static bool PrivatePipes()
        {
            return GetFileType(GetStdHandle(-10))==3 && GetFileType(GetStdHandle(-11))==3;
        }

        internal static SavedRegion SelectGame()
        {
            string root=PlaybackStore.Folder();
            using (var panel=new RegionPanel(new RegionStore(root),null,Rectangle.Empty,new RegionStore(root,true)))
            {
                panel.StartPosition=FormStartPosition.CenterScreen;
                panel.ShowInTaskbar=true;
                panel.TopMost=true;
                return panel.ShowDialog()==DialogResult.OK ? panel.Selection : null;
            }
        }

        internal static CaptionStyle ReadStyle(Stream input)
        {
            using (var reader=new BinaryReader(input,Key.Utf8,true))
            {
                int points=reader.ReadByte(), opacity=reader.ReadByte(), bg=reader.ReadByte(),
                    ink=reader.ReadByte(), length=reader.ReadByte();
                if (length==0 || length>192) throw new InvalidDataException("Invalid caption font length.");
                var name=reader.ReadBytes(length);
                if (name.Length!=length) throw new EndOfStreamException();
                return new CaptionStyle(Key.Utf8.GetString(name),points,opacity,0,bg,ink);
            }
        }

        internal static string StyleFrame(CaptionStyle style)
        {
            return string.Format(CultureInfo.InvariantCulture,"S{0}\t{1}\t{2}\t{3}\t{4}",
                style.Points,style.Opacity,style.BackgroundOpacity,style.TextOpacity,style.Family);
        }

        private static string LayoutToken(string name)
        {
            return name==null ? "-" : Key.Digest(Key.Utf8.GetBytes(name.ToUpperInvariant()));
        }

        private static string Save(WindowArea window,List<Rectangle> boxes,Rectangle active,
                                   string engine,string language,JapaneseMode mode,CaptionStyle style)
        {
            string root=PlaybackStore.Folder();
            var appearance=new CaptionAppearance();
            appearance.Load(root);
            if (style!=null) appearance.Style=new CaptionStyle(style.Family,style.Points,style.Opacity,
                appearance.Style.Palette,style.BackgroundOpacity,style.TextOpacity);
            using (var panel=new RegionPanel(new RegionStore(root),window,active,new RegionStore(root,true),name=>{
                if (!window.Unchanged()) throw new IOException("The window changed. Select the area again.");
                return GameSetup.Capture(name,window.Client,boxes,active,engine=="windows"?0:1,language,
                        boxes.Count>1?2:0,appearance.Style,appearance.Position,PlaybackStore.Load(root),mode);
            },saveOnly:true))
            {
                panel.StartPosition=FormStartPosition.CenterScreen;
                panel.ShowInTaskbar=true;
                panel.TopMost=true;
                panel.ShowDialog();
                return panel.SavedGame;
            }
        }

        internal static int Stream(WindowArea window,Rectangle box,SavedRegion saved,
                                   string engine,string language,JapaneseMode mode,
                                   Func<Rectangle,Task<string>> scan,Stream output)
        {
            var boxes=new List<Rectangle>();
            if (saved!=null)
            {
                using (var preview=new Picker(saved,window.Client))
                {
                    if (preview.ShowDialog()!=DialogResult.OK) return 2;
                    preview.Hide();
                    box=preview.RegionChosen;
                    if (saved.Game!=null) boxes.AddRange(preview.ConfirmedAreas);
                }
            }
            if (boxes.Count==0) boxes.Add(box);
            if (!boxes.Contains(box) || !window.Unchanged()) return 5;
            foreach (var b in boxes)
                if (!Desktop.ValidArea(b) || !window.Client.Contains(b) || Desktop.At(b)!=window.Handle) return 5;
            // Only confirmed, local rectangles are ever passed to the reader.
            return Run(box,window.Unchanged,()=>true,scan,output,boxes,window,engine,language,mode,saved);
        }

        private static string Coordinates(Rectangle b)
        {
            return string.Format(CultureInfo.InvariantCulture,"{0},{1},{2},{3}",b.Left,b.Top,b.Width,b.Height);
        }

        private static void Layout(Stream output,List<Rectangle> boxes,Rectangle box)
        {
            Write(output,"L"+Coordinates(box)+";"+string.Join(";",boxes.ConvertAll(Coordinates)));
        }

        internal static int Run(Rectangle box, Func<bool> unchanged, Func<bool> active,
                                Func<Rectangle,Task<string>> scan, Stream output,
                                List<Rectangle> boxes=null,WindowArea window=null,string engine=null,
                                string language=null,JapaneseMode mode=JapaneseMode.Original,SavedRegion saved=null)
        {
            using (var input=Console.OpenStandardInput())
            {
                Write(output,"B"+Coordinates(box));
                if (input.ReadByte()!=1) return 2;
                if (boxes==null) boxes=new List<Rectangle>{box};
                if (window!=null)
                {
                    // Session identity only. Do not send titles, paths or layout names to the editor.
                    if (!unchanged()) return 5;
                    string identity=window.Handle.ToInt64().ToString("X")+"-"+Desktop.OwnerId(window.Handle).ToString("X");
                    Write(output,"G"+Key.Digest(Key.Utf8.GetBytes(identity))+"\t"+LayoutToken(saved==null ? null : saved.Name));
                    if (saved!=null && saved.Game!=null) Write(output,StyleFrame(saved.Game.Style));
                    Write(output,"R"+engine+"\t"+language+"\t"+((int)mode).ToString(CultureInfo.InvariantCulture));
                    Layout(output,boxes,box);
                }
                // Only actions and bounded caption settings, never coordinates or paths.
                while (unchanged())
                {
                    var requested=Task.Run(()=>input.ReadByte());
                    int result=Pump(box,unchanged,active,scan,output,ms=>requested.Wait(ms),boxes,
                        b=>window==null || Desktop.Active(window.Handle,window.Bounds,b),b=>box=b);
                    if (result!=0) return result;
                    int command=requested.GetAwaiter().GetResult();
                    if (command==-1) return 0;
                    if (window==null || !unchanged()) return 5;
                    if (command==2)
                    {
                        using (var picker=new Picker(boxes.ToArray(),box,GameSetup.Limit))
                        {
                            picker.StreamInstructions(true);
                            if (picker.ShowDialog()==DialogResult.OK)
                            {
                                picker.Hide();
                                Rectangle b=picker.RegionChosen;
                                if (window.Unchanged() && window.Client.Contains(b) && Desktop.ValidArea(b) &&
                                    Desktop.At(b)==window.Handle && (boxes.Contains(b) || boxes.Count<GameSetup.Limit))
                                {
                                    if (!boxes.Contains(b)) boxes.Add(b);
                                    box=b;
                                }
                                else Write(output,"X");
                            }
                        }
                    }
                    else if (command==3) box=boxes[(boxes.IndexOf(box)+1)%boxes.Count];
                    else if (command==4 || command==5)
                    {
                        var name=Save(window,boxes,box,engine,language,mode,command==5 ? ReadStyle(input) : null);
                        if (name!=null) Write(output,"K"+LayoutToken(name));
                    }
                    else return 5;
                    if (!unchanged()) return 5;
                    Layout(output,boxes,box);
                    Write(output,"D");
                }
                return 5;
            }
        }

        internal static int Pump(Rectangle box, Func<bool> unchanged, Func<bool> active,
                                 Func<Rectangle,Task<string>> scan, Stream output, Func<int,bool> ended,
                                 List<Rectangle> boxes=null,Func<Rectangle,bool> clear=null,Action<Rectangle> switched=null)
        {
            if (!Desktop.ValidArea(box)) return 5;
            bool? live=null;
            string previous=null;
            var stable=new StableLine();
            var auto=boxes!=null && boxes.Count>1 ? new AutoAreas() : null;
            while (!ended(0))
            {
                if (!unchanged()) return 5;
                bool canRead=active() && (clear==null || clear(box));
                if (canRead!=live)
                {
                    Write(output,canRead ? "A" : "P");
                    live=canRead;
                    stable=new StableLine();
                }
                if (!canRead) { if (ended(160)) break; continue; }

                var next=auto==null ? box : auto.Next(boxes,box,stable);
                if (next!=box && (next.IsEmpty || !clear(next)))
                {
                    auto.SkipCovered(boxes,next);
                    if (ended(160)) break;
                    continue;
                }
                var pending=scan(next);
                bool stale=false;
                while (!pending.Wait(40))
                {
                    if (ended(0)) stale=true;
                    if (!unchanged()) return 5;
                    if (!active() || (clear!=null && !clear(next))) stale=true;
                }
                if (ended(0)) break;
                if (!unchanged()) return 5;
                if (stale || !active() || (clear!=null && !clear(next))) stable=new StableLine();
                else
                {
                    var raw=pending.GetAwaiter().GetResult();
                    bool blank=false;
                    var value=auto==null ? stable.Observe(raw) : auto.Observe(boxes,next,raw,out blank);
                    if (stable.ConfirmedBlank || blank) previous=null;
                    if (value!=null && box!=next)
                    {
                        box=next;
                        switched(box);
                        Layout(output,boxes,box);
                        previous=null;
                    }
                    if (value!=null && value!=previous)
                    {
                        Write(output,"T"+value);
                        previous=value;
                    }
                }
                if (ended(260)) break;
            }
            return 0;
        }

        private static void Write(Stream output,string frame)
        {
            var bytes=Key.Utf8.GetBytes(frame+"\n");
            output.Write(bytes,0,bytes.Length);
            output.Flush();
        }
    }

    internal sealed partial class Picker
    {
        internal void StreamInstructions(bool add=false)
        {
            instruction=InlineCaption.Polish ?
                "Zaznacz dialog. Odczyt działa tylko w aktywnym oknie. Esc anuluje." :
                "Select the dialogue. Reading pauses when you leave this window. Esc cancels.";
            if (add) instruction=InlineCaption.Polish ?
                "Obrysuj tekst w tym samym oknie albo kliknij istniejący obszar. Esc anuluje." :
                "Draw around text in the same window or click an existing area. Esc cancels.";
            AccessibleName=instruction;
        }
    }
}
