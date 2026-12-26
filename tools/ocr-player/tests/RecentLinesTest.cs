// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.IO;
namespace ScriptNeko.Ocr
{
    internal static class RecentLinesTest
    {
        private static void Check(bool ok) { if (!ok) throw new Exception("History or matching error."); }
        public static void Main()
        {
            var history=new RecentLines();
            history.Record(0); history.Record(0);
            history.Record(1); history.Record(0);
            Check(history.Count==3 && history.Move(-1)==1 && history.Past);
            Check(history.Move(-1)==0 && history.Move(-1)==-1 && history.Move(1)==1 && history.Move(1)==0);
            history.Break(); history.Record(0);
            Check(!history.Past && history.Count==4);
            for (int i=0;i<600;i++) history.Record(i);
            Check(history.Count==256 && history.Move(-1)==598);
            history.Reset(); Check(history.Count==0 && !history.Past && history.Move(1)==-1);
            string original="今日は学校から駅まで歩く。", noisy="今日は学校から択まで歩く。";
            Check(RecentLines.Similar(noisy,original));
            foreach (string other in new[]{"Turn left at 5", "Turn right at 4","Turn left at 4!","turn left at 4","Turn left at 4"})
                Check(!RecentLines.Similar("Turn left at 4",other));
            Check(!RecentLines.Similar("人","入"));
            string path=Path.Combine(Path.GetTempPath(),Guid.NewGuid().ToString("N"));
            try
            {
                var recording=new Recording(path+".ocr.json",false);
                recording.Add(original);
                recording.SetTranslation(0,"Walk");
                recording.Add(noisy);
                Check(RecentLines.Candidate(recording,1)==0 && recording.TranslationAt(1)=="");
                recording.ExportPatch(path+".snocr");
                var patch=new Patch(path+".snocr");
                Check(patch.Lookup(original)=="Walk" && patch.Lookup(noisy)==null);
                recording.Add(noisy.Replace('日','曰'));
                Check(RecentLines.Candidate(recording,1)==-1);
                var reopened=new Recording(path+".ocr.json",true);
                Check(reopened.Count==3 && reopened.TranslationAt(1)=="");
                Console.WriteLine("History and OCR comparison passed: A B A, blanks, bounds, collisions, exact-only patch, unchanged ambiguous readings.");
            }
            finally
            {
                File.Delete(path+".ocr.json");
                File.Delete(path+".snocr");
            }
        }
    }
}
