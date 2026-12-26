// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Drawing;

namespace ScriptNeko.Ocr
{
    internal sealed class CaptionPosition
    {
        private const int Units=10000;
        internal int X { get; private set; }
        internal int Y { get; private set; }
        internal bool Pinned { get { return X>=0; } }

        internal CaptionPosition(int x=-1,int y=-1)
        {
            if (x<0 || y<0 || x>Units || y>Units) Reset();
            else { X=x; Y=y; }
        }

        internal void Reset() { X=Y=-1; }

        // Normalize the travel of the top-left corner, so both near and far
        // edges remain reachable after changing monitor, font or line count.
        private static int Relative(long offset,int travel)
        {
            if (travel==0) return Units/2;
            return (int)((Math.Max(0,Math.Min(offset,travel))*Units+travel/2)/travel);
        }

        private static bool Fits(Rectangle box,Rectangle work)
        {
            return box.Width>0 && box.Height>0 && box.Width<=work.Width && box.Height<=work.Height &&
                (long)work.Left+work.Width<=int.MaxValue && (long)work.Top+work.Height<=int.MaxValue;
        }

        internal void Remember(Rectangle bounds,Rectangle work)
        {
            if (!Fits(bounds,work)) return;
            X=Relative((long)bounds.Left-work.Left,work.Width-bounds.Width);
            Y=Relative((long)bounds.Top-work.Top,work.Height-bounds.Height);
        }

        internal Rectangle Restore(Rectangle automatic,Rectangle work,Rectangle avoid)
        {
            if (!Fits(automatic,work)) return Rectangle.Empty;
            if (Pinned)
            {
                automatic.X=work.Left+(int)(((long)(work.Width-automatic.Width)*X+Units/2)/Units);
                automatic.Y=work.Top+(int)(((long)(work.Height-automatic.Height)*Y+Units/2)/Units);
            }
            else if (work.Contains(automatic) && Clear(automatic,avoid,0)) return automatic;
            return Constrain(automatic,work,avoid);
        }

        private static bool Clear(Rectangle box,Rectangle avoid,int gap)
        {
            return avoid.Width<=0 || avoid.Height<=0 ||
                (long)box.Right+gap<=avoid.Left || (long)box.Bottom+gap<=avoid.Top ||
                (long)avoid.Left+avoid.Width+gap<=box.Left || (long)avoid.Top+avoid.Height+gap<=box.Top;
        }

        internal static Rectangle Constrain(Rectangle requested,Rectangle work,Rectangle avoid)
        {
            if (!Fits(requested,work)) return Rectangle.Empty;
            int maxX=work.Right-requested.Width, maxY=work.Bottom-requested.Height;
            int x=Math.Max(work.Left,Math.Min(requested.X,maxX));
            int y=Math.Max(work.Top,Math.Min(requested.Y,maxY));
            var clipped=new Rectangle(x,y,requested.Width,requested.Height);
            Rectangle best=Rectangle.Empty;
            double distance=double.MaxValue;
            void Consider(long left,long top)
            {
                if (left<work.Left || left>maxX || top<work.Top || top>maxY) return;
                double dx=left-requested.Left, dy=top-requested.Top;
                double d=dx*dx+dy*dy;
                if (d>=distance) return;
                distance=d;
                best=new Rectangle((int)left,(int)top,requested.Width,requested.Height);
            }
            // The nearest legal position is either the clamped point or its
            // projection onto one of the four exclusion edges.
            for (int gap=8;gap>=0;gap-=8)
            {
                if (Clear(clipped,avoid,gap)) return clipped;
                Consider(x,(long)avoid.Top-requested.Height-gap);
                Consider(x,(long)avoid.Top+avoid.Height+gap);
                Consider((long)avoid.Left-requested.Width-gap,y);
                Consider((long)avoid.Left+avoid.Width+gap,y);
                if (!best.IsEmpty) return best;
            }
            return Rectangle.Empty;
        }
    }
}
