// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;

namespace ScriptNeko.Ocr
{
    // Read one confirmed rectangle per tick. Stay on a populated area. Only
    // probe alternatives after two blank frames, never scan the whole game.
    internal sealed class AutoAreas
    {
        private Rectangle active, trial;
        private StableLine session, frames;
        private int attempts,singleFrames;

        internal Rectangle Next(IList<Rectangle> allowed,Rectangle current,StableLine token)
        {
            if (session!=token || active!=current || !allowed.Contains(trial))
            {
                session=token;
                active=trial=current;
                ResetFrames();
            }
            return allowed.Contains(trial) ? trial : Rectangle.Empty;
        }

        private void ResetFrames() { frames=new StableLine(); attempts=singleFrames=0; }

        private static bool SingleIdeograph(string text)
        {
            return text.Length==1 && ((text[0]>='\u3400' && text[0]<='\u4DBF') ||
                (text[0]>='\u4E00' && text[0]<='\u9FFF'));
        }

        // Punctuation, cursors, button numbers and repeated glyphs are common
        // false positives. A deliberate single read (F6/F7) bypasses this filter.
        internal static bool Useful(string text)
        {
            int letters=0, visible=0;
            char first='\0';
            bool distinct=false;
            foreach (char c in text)
            {
                if (c=='\uFFFD') return false;
                if (Char.IsWhiteSpace(c)) continue;
                visible++;
                if (!Char.IsLetter(c)) continue;
                if (++letters==1) first=c;
                else if (first!=c) distinct=true;
            }
            return SingleIdeograph(text) || (distinct && letters*3>=visible);
        }

        // A probe never contributes samples to another area. The caller switches
        // the active box only after a stable, usable line has been returned.
        internal string Observe(IList<Rectangle> allowed,Rectangle box,string raw,out bool clear)
        {
            clear=false;
            if (box.IsEmpty || trial!=box || !allowed.Contains(box) || !allowed.Contains(active))
            {
                session=null;
                return null;
            }
            string text=Key.Clean(raw);
            string confirmed=frames.Observe(Useful(text) ? text : "");
            // Common one-kanji choices such as 左 need an extra observation.
            if (confirmed==null) singleFrames=0;
            else if (SingleIdeograph(confirmed) && ++singleFrames<2) return null;
            if (confirmed!=null)
            {
                active=box;
                attempts=0;
                return confirmed;
            }
            attempts++;
            if (frames.ConfirmedBlank || (trial!=active && attempts>=4))
            {
                clear=true;
                trial=allowed[(allowed.IndexOf(box)+1)%allowed.Count];
                ResetFrames();
            }
            return null;
        }

        internal void SkipCovered(IList<Rectangle> allowed,Rectangle box)
        {
            if (box==active || trial!=box || !allowed.Contains(box)) return;
            trial=allowed[(allowed.IndexOf(box)+1)%allowed.Count];
            ResetFrames();
        }
    }

    internal sealed partial class MainForm
    {
        private readonly AutoAreas autoAreas=new AutoAreas();
        private bool SwitchAreas { get { return cadence.SelectedIndex==2 && sessionAreas.Count>1; } }

        private void ReadNextArea()
        {
            if (Manual || pickingChoice || clearAfter!=0 || reading || !running || choosingStyle ||
                inlineEdit!=null || closing || HoldingLine) return;
            var box=SwitchAreas ? autoAreas.Next(sessionAreas,region,stable) : region;
            if (box!=region && !box.IsEmpty && IsActive() &&
                (!bound.Client.Contains(box) || !active(target,targetBounds,box)))
            {
                autoAreas.SkipCovered(sessionAreas,box);
                return;
            }
            Scan(box,false);
        }

        private string ConfirmFrame(Rectangle box,string text,bool once,out bool clear)
        {
            if (!once && SwitchAreas)
            {
                string result=autoAreas.Observe(sessionAreas,box,text,out clear);
                if (result!=null && box!=region)
                {
                    UseSessionArea(box);
                    UpdateHome();
                }
                return result;
            }
            string value=once ? Key.Clean(text) : stable.Observe(text);
            clear=once || stable.ConfirmedBlank;
            return value;
        }
    }
}
