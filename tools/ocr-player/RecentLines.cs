// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace ScriptNeko.Ocr
{
    internal sealed class RecentLines
    {
        private readonly List<int> rows=new List<int>();
        private bool gap;
        internal int Cursor { get; private set; }
        internal int Count { get { return rows.Count; } }
        internal bool Past { get { return Cursor+1<Count; } }
        internal void Break() { gap=true; }
        internal void Reset() { rows.Clear(); Cursor=0; gap=false; }

        internal void Record(int index)
        {
            if (index<0) return;
            if (gap || Count==0 || rows[Count-1]!=index)
            {
                if (Count==256) rows.RemoveAt(0);
                rows.Add(index);
            }
            Cursor=Count-1;
            gap=false;
        }

        internal int Move(int delta)
        {
            if (Count==0 || (delta!=-1 && delta!=1)) return -1;
            int next=Cursor+delta;
            if (next<0 || next>=Count) return -1;
            Cursor=next;
            return rows[Cursor];
        }

        // Review only. No substitutions, inferred aliases or extra patch keys.
        internal static bool Similar(string a,string b)
        {
            if (a.Length<8 || a.Length>512 || a.Length!=b.Length) return false;
            const string pairs="口ロ力カ夕タ二ニ工エ入人土士未末日曰牛午ソンシツ駅択Ilrn";
            bool changed=false;
            for (int i=0;i<a.Length;i++)
            {
                if (a[i]==b[i]) continue;
                if (changed) return false;
                int at=pairs.IndexOf(a[i]);
                if (at<0 || pairs[at^1]!=b[i]) return false;
                changed=true;
            }
            return changed;
        }

        internal static int Candidate(Recording file,int index)
        {
            if (index<0 || index>=file.Count || file.TranslationAt(index).Length!=0) return -1;
            int found=-1;
            string current=file.SourceAt(index);
            for (int i=Math.Max(0,file.Count-256);i<file.Count;i++)
            {
                if (index==i || !Similar(current,file.SourceAt(i))) continue;
                if (found>=0) return -1;
                found=i;
            }
            return found>=0 && file.TranslationAt(found).Length>0 ? found : -1;
        }
    }

    internal sealed partial class MainForm
    {
        private readonly RecentLines recent=new RecentLines();

        private void StepCaption(int offset)
        {
            if (inlineCaption==null || !inlineCaption.Displayed || inlineEdit!=null ||
                !running || player || choosingStyle || pickingChoice || !CanEditSavedLine() || !SaveEdit()) return;
            if (offset==0) { CompareCaption(); return; }
            int next=recent.Move(offset);
            if (next<0 || next>=recording.Count) return;
            generation++;
            clearAfter=0;
            stable=new StableLine();
            current=next;
            ShowLine(next);
            preview.Text=recording.SourceAt(next);
            ShowCapture(inlineRegion);
            inlineCaption.RevealHeader();
        }

        private void CompareCaption()
        {
            int row=current;
            var log=recording;
            int candidate=RecentLines.Candidate(log,row);
            if (candidate<0) return;
            string translation=log.TranslationAt(candidate);
            if (translation.Length>512) { ShowEditor(); return; }
            choosingStyle=true;
            generation++;
            stable=new StableLine();
            try
            {
                var confirm=MessageBox.Show(inlineCaption,
                    Ui("New reading","Nowy odczyt")+"\n"+log.SourceAt(row)+"\n\n"+
                    Ui("Similar original","Podobny oryginał")+"\n"+log.SourceAt(candidate)+"\n\n"+
                    Ui("Translation","Przekład")+"\n"+translation+"\n\n"+
                    Ui("Use this translation for the new line?","Użyć tego przekładu dla nowej kwestii?"),
                    Ui("Possible OCR error","Możliwy błąd OCR"),MessageBoxButtons.YesNo,
                    MessageBoxIcon.Question,MessageBoxDefaultButton.Button2);
                if (!running || closing || log!=recording || row!=current || !SameWindow()) return;
                if (confirm==DialogResult.Yes && log.TranslationAt(row).Length==0)
                {
                    log.SetTranslation(row,translation);
                    ShowLine(row);
                }
                ShowCapture(inlineRegion);
            }
            finally { choosingStyle=false; }
        }
    }
}
