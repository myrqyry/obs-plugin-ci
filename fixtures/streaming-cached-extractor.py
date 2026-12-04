#!/usr/bin/python3
import json,os,pathlib,shutil,sys
args=sys.argv[1:]
root=pathlib.Path(__file__).resolve().parent.parent
url="https://www.tiktok.com/@fixture/video/6742501081818877190"
assert args[-2:]==["--",url]
assert args[args.index("--use-extractors")+1]=="tiktok"
mode=os.environ["PROBE_MODE"]
assert mode in ("positive","bad-host","bad-size","controls")
clip=root/"clip.mp4"
with (root/(mode+".calls")).open("a") as f:f.write(json.dumps(args)+"\n")
if "-J" in args:
    print(json.dumps({"id":"6742501081818877190","title":"Deterministic fixture","extractor_key":"TikTok","availability":"public","duration":8 if mode=="controls" else 4,"formats":[{"format_id":"h264_fixture","url":"https://v16-webapp-prime.us.tiktok.com/fixture.mp4" if mode!="bad-host" else "https://invalid.example/fixture.mp4","protocol":"https","ext":"mp4","vcodec":"h264","acodec":"aac","width":64,"height":64,"filesize":clip.stat().st_size+(1 if mode=="bad-size" else 0)}]}))
else:
    assert args[args.index("-f")+1].startswith('h264_fixture[protocol=https][ext=mp4][vcodec=h264][acodec=aac]')
    output=pathlib.Path(args[args.index("-o")+1])
    assert output.name=="clip.mp4" and output.parent.parent==root/"tmp" and output.parent.name.startswith("obs-tiktok-")
    shutil.copyfile(clip,output)
