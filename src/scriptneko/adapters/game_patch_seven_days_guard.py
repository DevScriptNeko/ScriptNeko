# SPDX-License-Identifier: GPL-3.0-only
"""Seven Days exact-stock ASF stream and decode guard for externally prepared movies."""
import os
from pathlib import Path
import re
import subprocess
from struct import error as StructError
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.adapters.game_patch_root_letter_wmv import packet_trace
from scriptneko.sdk import GameAssetError
from .game_patch_seven_days_asf import playback_duration


def require(condition, message):
    if not condition:
        raise GameAssetError('invalid',message)


def playback(path):
    try:
        return playback_duration(path)
    except (OSError, ValueError, StructError) as error:
        raise GameAssetError('invalid', 'Expected bounded, unprotected Seven Days ASF media') from error


def split(streams,packets):
    require(len(streams)==2 and {row['codec_type'] for row in streams}=={'video','audio'},
            'Expected exactly one native video stream and one native audio stream')
    by_kind = {row['codec_type']:row for row in streams}
    require(len({row['index'] for row in streams})==2,'ASF stream identities are ambiguous')
    counts = {}
    for kind, row in by_kind.items():
        counts[kind] = [{name:value for name,value in packet.items() if name!='stream_index'}
                        for packet in packets if packet['stream_index']==row['index']]
    require(sum(map(len,counts.values()))==len(packets) and all(counts.values()),'Unexpected ASF packets')
    return by_kind,counts


FRAME_LOG = re.compile(rb'^\[Parsed_showinfo_\d+ @ [0-9a-fA-F]+\]\s+n:\s*(\d+)\s+pts:\s*(-?\d+)\s', re.M)
TIME_BASE_LOG = re.compile(rb'^\[Parsed_showinfo_\d+ @ [0-9a-fA-F]+\]\s+config in time_base:\s*(\d+/\d+),', re.M)
MAX_FRAME_LOG = 8 * 1024**2


def decoded_presentation_clock(tool, path, log, checkpoint):
    # The native guard needs decoded timestamps, not a SHA of each raw frame.
    # Keep the strict decode and inspect every presentation timestamp.
    args = [
        str(tool), '-hide_banner', '-loglevel', 'info', '-nostdin', '-nostats', '-xerror',
        '-err_detect', 'explode', '-protocol_whitelist', 'file', '-f', 'asf',
        '-threads', '2', '-copyts', '-i', str(path), '-map', '0:v:0', '-an',
        '-vf', 'showinfo=checksum=0', '-fps_mode', 'passthrough', '-f', 'null', '-',
    ]
    environment = {key:value for key,value in os.environ.items() if key.upper()!='FFREPORT'}
    with log.open('xb') as handle, subprocess.Popen(
        args,cwd=tool.parent,env=environment,stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,stderr=handle,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),
    ) as process:
        deadline = monotonic()+180
        try:
            while process.poll() is None:
                checkpoint()
                if monotonic()>=deadline or log.stat().st_size>MAX_FRAME_LOG:
                    raise GameAssetError('decoder_timeout','Seven Days movie exceeded the bounded strict decode budget')
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
            require(process.returncode==0 and log.stat().st_size<=MAX_FRAME_LOG,
                    'Prepared Seven Days movie failed strict decoding')
        finally:
            if process.poll() is None:
                process.kill()
    trace = log.read_bytes()
    rows = [(int(index),int(pts)) for index,pts in FRAME_LOG.findall(trace)]
    require(TIME_BASE_LOG.findall(trace)==[b'1/1000'] and bool(rows)
            and all(index==expected for expected,(index,_) in enumerate(rows)),
            'Prepared Seven Days movie has an unexpected decoded clock trace')
    return [pts for _,pts in rows]


def guard(stock,candidate,work,tools,checkpoint):
    probe,decoder = tools
    source_duration = playback(stock)
    require(0<source_duration<=420*10_000_000 and playback(candidate)==source_duration,
            'Prepared Seven Days movie changes native ASF playback duration')
    with TemporaryDirectory(dir=work,prefix='sn-asf-guard-') as folder:
        room = Path(folder)
        before,original = split(*packet_trace(probe,stock,room/'stock.json',checkpoint))
        after,prepared = split(*packet_trace(probe,candidate,room/'prepared.json',checkpoint))
        audio = ('codec_name','codec_tag_string','sample_rate','channels','channel_layout','start_pts',
                 'time_base','extradata_hash')
        video = ('codec_name','codec_tag_string','width','height','pix_fmt','start_pts','time_base')
        require(all(before['audio'].get(key)==after['audio'].get(key) for key in audio)
                and before['audio']['codec_name'] in {'wmav2','wmapro'} and original['audio']==prepared['audio'],
                'Prepared Seven Days movie changes the captured audio or audio timestamps')
        require(all(before['video'].get(key)==after['video'].get(key) for key in video)
                and before['video']['codec_name'] in {'wmv2','wmv3'}
                and (before['video']['width'],before['video']['height'])==(1920,1080),
                'Prepared Seven Days movie changes native video dimensions or codec')
        source_clocks = [(row.get('pts'),row.get('dts')) for row in original['video']]
        output_clocks = [(row.get('pts'),row.get('dts')) for row in prepared['video']]
        require(len(source_clocks)<=16_000 and all(type(pts) is int and pts==dts for pts,dts in source_clocks)
                and all(a[0]<b[0] for a,b in zip(source_clocks,source_clocks[1:])) and source_clocks==output_clocks,
                'Prepared Seven Days movie changes native picture timestamps')
        require([row.get('data_hash') for row in original['video']]!=[row.get('data_hash') for row in prepared['video']],
                'Prepared Seven Days movie has no altered picture packets')
        decoded = decoded_presentation_clock(decoder,candidate,room/'decoded.log',checkpoint)
        require(decoded==[pts for pts,_ in source_clocks],'Prepared Seven Days movie changes the decoded frame timeline')
    return dict(packets=len(source_clocks),audio_packets=len(original['audio']),decoded_frames=len(decoded),
                duration_100ns=source_duration,video_format=after['video']['codec_name'])
