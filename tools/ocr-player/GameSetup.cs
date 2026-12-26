// SPDX-License-Identifier: GPL-3.0-only
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Runtime.Serialization;

namespace ScriptNeko.Ocr
{
    internal sealed partial class SavedRegion
    {
        // Optional in the data contract to keep legacy regions byte-compatible.
        // Layouts are written to a separate file so older readers cannot drop fields.
        [DataMember(EmitDefaultValue=false)] internal GameSetup Game { get; set; }
    }

    [DataContract]
    internal sealed class GameSetup
    {
        internal const int Limit=8;
        [DataMember(IsRequired=true)] internal int Engine { get; private set; }
        [DataMember(IsRequired=true)] internal string Language { get; private set; }
        [DataMember(IsRequired=true)] internal int Cadence { get; private set; }
        [DataMember(IsRequired=true)] internal int Selected { get; private set; }
        [DataMember(EmitDefaultValue=false)] internal JapaneseMode Japanese { get; private set; }
        // Client-relative XY and size of each extra area. No device, process,
        // screen position, window title, file path, dialogue or recording ID.
        [DataMember(IsRequired=true)] private int[] boxes;
        [DataMember(IsRequired=true)] private string font;
        [DataMember(IsRequired=true)] private int points, opacity, palette, backdrop, ink, x, y;
        [DataMember(IsRequired=true)] private int subtitlePoints, subtitleOpacity, subtitlePalette;
        [DataMember(IsRequired=true)] private bool below, original;
        internal int Count { get { return 1+boxes.Length/4; } }
        internal CaptionStyle Style { get { return new CaptionStyle(font,points,opacity,palette,backdrop,ink); } }
        internal CaptionPosition Position { get { return new CaptionPosition(x,y); } }
        internal PlaybackStyle Subtitles { get { return new PlaybackStyle(subtitlePoints,subtitleOpacity,subtitlePalette,below,original); } }

        private GameSetup() { }
        internal static SavedRegion Capture(string name,Rectangle client,IList<Rectangle> areas,Rectangle current,
            int engine,string language,int cadence,CaptionStyle style,CaptionPosition position,PlaybackStyle player,
            JapaneseMode japanese=JapaneseMode.Original)
        {
            if (areas.Count<1 || areas.Count>Limit || !areas.Contains(current)) throw Invalid();
            var saved=SavedRegion.Capture(name,client,current);
            int index=areas.IndexOf(current);
            var values=new List<int>();
            for (int i=0;i<areas.Count;i++) if (i!=index)
            {
                var b=SavedRegion.Capture(name,client,areas[i]).Box;
                values.AddRange(new[]{b.X,b.Y,b.Width,b.Height});
            }
            saved.Game=new GameSetup {
                Engine=engine, Language=language, Cadence=cadence, Selected=index, boxes=values.ToArray(),
                font=style.Family, points=style.Points, opacity=style.Opacity, palette=style.Palette,
                backdrop=style.BackgroundOpacity, ink=style.TextOpacity, x=position.X, y=position.Y,
                subtitlePoints=player.Points, subtitleOpacity=player.Opacity, subtitlePalette=player.Palette,
                below=player.Below, original=player.Original, Japanese=japanese
            };
            saved.Validate();
            return saved;
        }

        private static InvalidDataException Invalid() { return new InvalidDataException("Invalid saved game layout."); }

        internal void Validate(SavedRegion saved)
        {
            if (boxes==null || boxes.Length%4!=0 || Count>Limit || Selected<0 || Selected>=Count ||
                Engine<0 || Engine>1 || Cadence<0 || Cadence>2 || !RegionStore.ValidName(Language) ||
                Position.X!=x || Position.Y!=y) throw Invalid();
            foreach (char c in Language)
                if (!Char.IsLetterOrDigit(c) && c!='_' && c!='-') throw Invalid();
            if (!JapaneseText.Valid(Japanese) || (Japanese!=JapaneseMode.Original &&
                (Engine!=1 || !JapaneseText.Supported(Language)))) throw Invalid();
            _=Style;
            _=Subtitles;
            Map(saved,new Rectangle(0,0,saved.Width,saved.Height),false,saved.Box);
        }

        internal Rectangle[] Map(SavedRegion saved,Rectangle client,bool fit,Rectangle selected)
        {
            var source=new Rectangle(0,0,saved.Width,saved.Height);
            var result=new Rectangle[Count];
            var seen=new HashSet<Rectangle>();
            for (int i=0,j=0;i<Count;i++)
            {
                if (i==Selected) result[i]=selected;
                else
                {
                    var box=new Rectangle(boxes[j],boxes[j+1],boxes[j+2],boxes[j+3]);
                    result[i]=SavedRegion.Capture(saved.Name,source,box).Map(client,fit);
                    j+=4;
                }
                if (!seen.Add(result[i])) throw Invalid();
                SavedRegion.Capture(saved.Name,client,result[i]);
            }
            return result;
        }

        internal int Reader(string[] windows,string[] tess)
        {
            int slot=Array.IndexOf(Engine==0 ? windows : tess,Language);
            if (slot<0) throw new InvalidOperationException("Install "+Language+" for "+
                (Engine==0 ? "Windows OCR" : "Tesseract")+" before restoring this layout.");
            return slot;
        }

        internal static bool Separate(bool sameWindow,string previous,string next)
        {
            return !sameWindow || (previous!=null && next!=null &&
                !String.Equals(previous,next,StringComparison.OrdinalIgnoreCase));
        }
    }

    internal sealed partial class MainForm
    {
        private WindowArea recordingWindow;
        private string layoutName,recordingLayout;

        private SavedRegion Snapshot(string name)
        {
            if (!SameWindow() || language.SelectedIndex<0 || language.SelectedIndex>=Codes.Length)
                throw new InvalidOperationException("Select the game window and language first.");
            return GameSetup.Capture(name,bound.Client,sessionAreas,region,engine.SelectedIndex,
                Codes[language.SelectedIndex],cadence.SelectedIndex,appearance.Style,appearance.Position,
                playbackStyle.WithSize((int)size.Value),JapaneseOptions);
        }

        private void RestoreGame(SavedRegion saved,Rectangle[] boxes,WindowArea window)
        {
            var game=saved.Game;
            int slot=game.Reader(windows,tess);
            if (boxes==null || boxes.Length!=game.Count)
                throw new InvalidOperationException("Preview all areas first.");
            foreach (var b in boxes)
                if (!Desktop.ValidArea(b) || !window.Client.Contains(b) || Desktop.At(b)!=window.Handle)
                    throw new InvalidOperationException("Keep every area visible in the selected window.");
            BindArea(window,boxes[game.Selected]);
            sessionAreas.Clear();
            sessionAreas.AddRange(boxes);
            layoutName=saved.Name;
            engine.SelectedIndex=game.Engine;
            language.SelectedIndex=slot;
            JapaneseOptions=game.Japanese;
            cadence.SelectedIndex=game.Cadence;
            appearance.Style=game.Style;
            appearance.Position=game.Position;
            playbackStyle=game.Subtitles;
            size.Value=playbackStyle.Points;
            State("Layout ready. Press Start to read.");
        }

        private bool NewRecordingRequired()
        {
            return recording==null || (recordingWindow!=null &&
                GameSetup.Separate(recordingWindow.SameOwner(bound),recordingLayout,layoutName));
        }
    }
}
