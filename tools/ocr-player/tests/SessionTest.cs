// SPDX-License-Identifier: GPL-3.0-only
// All frames, coordinates and game names are synthetic. No windows or desktop capture.
using System;
using System.Drawing;
using System.IO;

namespace ScriptNeko.Ocr
{
    internal static class SessionTest
    {
        private static int checks;
        private static void Check(bool value,string label)
        {
            if (!value) throw new Exception(label);
            checks++;
        }
        private static void Reject(Action action)
        {
            try { action(); }
            catch (InvalidDataException) { checks++; return; }
            catch (InvalidOperationException) { checks++; return; }
            throw new Exception("Invalid input accepted");
        }

        private static readonly Rectangle client=new Rectangle(-1920,-830,1600,900);
        private static readonly Rectangle dialogue=new Rectangle(-1800,-130,1300,150);
        private static readonly Rectangle choice=new Rectangle(-1800,-530,300,75);
        private static readonly Rectangle other=new Rectangle(-1400,-530,300,75);
        private static readonly Rectangle[] allowed={dialogue,choice,other};

        private static void Profiles(string root)
        {
            var store=new RegionStore(root,true);
            var legacy=new RegionStore(root);
            var preset=GameSetup.Capture("星空",client,allowed,choice,1,"jpn_vert",2,
                new CaptionStyle("Yu Gothic",23,80,2,68,95),new CaptionPosition(2300,8000),
                new PlaybackStyle(31,72,3,true,true));
            var single=SavedRegion.Capture("single",client,dialogue);
            legacy.Save(single);
            string oldPath=Path.Combine(root,"regions-v1.json"), path=Path.Combine(root,"games-v1.json");
            string old=File.ReadAllText(oldPath);
            Check(!old.Contains("Game"),"Legacy format changed");
            Reject(()=>legacy.Save(preset));
            Reject(()=>store.Save(single));
            store.Save(preset);
            var second=GameSetup.Capture("夕焼け",client,new[]{other},other,0,"en-US",1,new CaptionStyle(),
                new CaptionPosition(),new PlaybackStyle());
            store.Save(second);
            var fresh=new RegionStore(root,true).List();
            Check(fresh.Length==2,"Layout count");
            var entry=Array.Find(fresh,b=>b.Name=="星空");
            var game=entry.Game;
            Check(game.Cadence==2 && game.Selected==1 && game.Count==3,"Order or mode lost");
            Check(game.Reader(new[]{"en-US"},new[]{"eng","jpn_vert"})==1 && game.Engine==1,"Reader changed");
            Reject(()=>game.Reader(new[]{"jpn_vert"},new[]{"jpn"}));
            Check(game.Style.Family=="Yu Gothic" && game.Style.Points==23 && game.Style.Opacity==80 &&
                game.Style.Palette==2 && game.Style.BackgroundOpacity==68 && game.Style.TextOpacity==95,"Caption");
            Check(game.Position.X==2300 && game.Position.Y==8000 && game.Subtitles.Points==31 &&
                game.Subtitles.Below && game.Subtitles.Original && game.Subtitles.Palette==3 &&
                game.Subtitles.Opacity==72,"Position or playback");
            var independent=Array.Find(fresh,b=>b.Name=="夕焼け").Game;
            Check(independent.Count==1 && independent.Engine==0 && independent.Cadence==1 &&
                !independent.Position.Pinned && independent.Style.Points==14,"Settings leaked between games");
            foreach (int dpi in new[]{96,144,192,240,288})
            foreach (bool fit in new[]{true,false})
            {
                var resized=new Rectangle(50,-1600,1600*dpi/96,1200*dpi/96);
                var restored=game.Map(entry,resized,fit,entry.Map(resized,fit));
                for (int i=0;i<allowed.Length;i++)
                    Check(restored[i]==SavedRegion.Capture("x",client,allowed[i]).Map(resized,fit),
                        "Projection error at DPI "+dpi);
            }
            Reject(()=>game.Map(entry,client,true,dialogue));
            Reject(()=>game.Map(entry,new Rectangle(0,0,120,60),false,new Rectangle(1,1,50,24)));
            Reject(()=>GameSetup.Capture("bad",client,new[]{choice,choice},choice,1,"en",0,new CaptionStyle(),
                new CaptionPosition(),new PlaybackStyle()));
            Reject(()=>GameSetup.Capture("bad",client,new Rectangle[9],choice,1,"en",0,new CaptionStyle(),
                new CaptionPosition(),new PlaybackStyle()));
            var original=File.ReadAllText(path);
            Check(!original.Contains("-1800") && !original.Contains("-530") && !original.Contains("Handle") &&
                !original.Contains("dialogue") && !original.Contains(root),"Unexpected saved data");
            foreach (var bad in new[]{original+"!",original.Substring(0,original.Length-2),
                original.Replace("jpn_vert","../test"),original.Replace("\"Selected\":1","\"Selected\":7"),
                original.Replace("\"Cadence\":2","\"Cadence\":9"),original.Replace("\"points\":23","\"points\":50"),
                original.Replace("\"Engine\":1","\"Engine\":-1"),original.Replace("\"x\":2300","\"x\":12000")})
            {
                Check(bad!=original,"Invalid test setup");
                File.WriteAllText(path,bad,Key.Utf8);
                Reject(()=>store.List());
                Reject(()=>store.Save(second));
                Check(File.ReadAllText(path)==bad,"Damaged layout overwritten");
            }
            File.WriteAllText(path,original,Key.Utf8);
            store.Delete("星空");
            Check(store.List().Length==1 && File.ReadAllText(oldPath)==old,"Delete affected other layouts");
            Check(WindowArea.SameIdentity(new IntPtr(4),33,new IntPtr(4),33),"Same window");
            Check(!WindowArea.SameIdentity(new IntPtr(4),33,new IntPtr(4),34),"Reused handle authorized");
            Check(!WindowArea.SameIdentity(new IntPtr(4),33,new IntPtr(5),33),"Different window authorized");
            Check(!WindowArea.SameIdentity(IntPtr.Zero,0,IntPtr.Zero,0),"Missing owner authorized");
            Check(GameSetup.Separate(false,"First","First"),"Switched window reused recording");
            Check(GameSetup.Separate(false,null,null),"Switched unnamed game reused recording");
            Check(GameSetup.Separate(true,"First","Second"),"Named games mixed");
            Check(!GameSetup.Separate(true,"First","FIRST"),"Same game lost recording");
            Check(!GameSetup.Separate(true,null,"First"),"Saving the first layout split the recording");
            Console.WriteLine("Game layouts, reader and styling, 100/150/200/250/300%, fit/fill, validation, identity passed.");
        }

        private static void Switching(string root)
        {
            var reader=new AutoAreas();
            var token=new StableLine();
            var current=dialogue;
            var path=Path.Combine(root,"test.ocr.json");
            var recording=new Recording(path,false);
            Action<Rectangle,string,string> tick=(box,text,expected)=>{
                Check(reader.Next(allowed,current,token)==box,"Unexpected box reading "+text);
                bool clear;
                string line=reader.Observe(allowed,box,text,out clear);
                Check(line==expected,"Unexpected confirmation "+line);
                if (line!=null) { current=box; recording.Add(line); }
            };
            foreach (var noise in new[]{"","\t","➤","...","35","ＩＩＩ","a","A--------Z","\uFFFDHello"})
                Check(!AutoAreas.Useful(noise),"Noise qualified");
            tick(dialogue,"Hello",null);
            tick(dialogue,"Hello","Hello");
            tick(dialogue,"",null);
            tick(dialogue,"Hello",null);
            tick(dialogue,"Hello","Hello");
            tick(dialogue,"➤",null);
            tick(dialogue,"➤",null);
            tick(choice,"A glitch",null);
            tick(choice,"Go right",null);
            tick(choice," Go   right  ","Go right");
            Check(current==choice,"Uncommitted choice");
            tick(choice,"",null);
            tick(choice,"",null);
            tick(other,"右",null);
            tick(other,"右",null);
            tick(other,"右","右");
            tick(other,"",null);
            tick(other,"",null);
            tick(dialogue,"Back home",null);
            token=new StableLine();
            tick(other,"",null);
            tick(other,"",null);
            tick(dialogue,"Back home",null);
            tick(dialogue,"Back home","Back home");
            tick(dialogue,"",null);
            tick(dialogue,"",null);
            reader.SkipCovered(allowed,choice);
            tick(other,"Another line",null);
            token=new StableLine();
            current=choice;
            tick(choice,"Another line",null);
            tick(choice,"...",null);
            tick(choice,"...",null);
            tick(other,"noise one",null);
            tick(other,"noise two",null);
            tick(other,"noise three",null);
            tick(other,"noise four",null);
            tick(dialogue,"Hello",null);
            tick(dialogue,"Hello","Hello");
            Check(reader.Next(allowed,client,token)==Rectangle.Empty,"Unselected box allowed");
            var result=new Recording(path,true);
            Check(result.Count==4 && result.SourceAt(0)=="Hello" && result.SourceAt(1)=="Go right" &&
                result.SourceAt(2)=="右" && result.SourceAt(3)=="Back home","Noise saved or signal lost");
            result.SetTranslation(1,"W prawo");
            result.SetTranslation(2,"Prawo");
            var patch=Path.Combine(root,"test.snocr");
            result.ExportPatch(patch);
            var read=new Patch(patch);
            Check(read.Count==2 && read.Lookup("右")=="Prawo" && read.Lookup("Go right")=="W prawo" &&
                read.Lookup("A glitch")==null,"Patch contamination");
            Console.WriteLine("Dialogue, choices, noise, stale sample, covered area, manual reset, recording and patch passed.");
        }

        public static void Main()
        {
            string root=Path.Combine(Path.GetTempPath(),"sn-areas-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(root);
            try
            {
                Profiles(root);
                Switching(root);
                Console.WriteLine("SessionTest passed, "+checks+" checks.");
            }
            finally
            {
                foreach (var file in new[]{"regions-v1.json","games-v1.json","test.ocr.json","test.snocr"})
                    File.Delete(Path.Combine(root,file));
                Directory.Delete(root);
            }
        }
    }
}
