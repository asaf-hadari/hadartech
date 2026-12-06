# Generates the sample conversation with espeak-ng (Hebrew phonemes):  cd colab/sample && python make_audio.py
import subprocess, sys
from dialogue import SPEAKERS, LINES
def ph(s):
    s = s.lower().replace("-", "")
    return s.replace("kh", "X").replace("sh", "S").replace("r", 'Q"').replace("y", "j")
parts = []
silence = "sil.wav"
subprocess.run(["ffmpeg","-loglevel","error","-y","-f","lavfi","-i","anullsrc=r=22050:cl=mono","-t","0.7",silence],check=True)
t = 0.0; script = []
for i, (spk, he, rom) in enumerate(LINES):
    voice, pitch = SPEAKERS[spk]
    f = f"l{i:02d}.wav"
    subprocess.run(["espeak-ng","-v",voice,"-p",str(pitch),"-s","145","-g","4","-w",f,"[["+ph(rom)+"]]"],check=True)
    d = float(subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f],capture_output=True,text=True).stdout)
    m, s = divmod(int(t), 60)
    script.append(f"[{m:02d}:{s:02d}] {spk}: {he}")
    parts += [f, silence]; t += d + 0.7
open("list.txt","w").write("".join(f"file '{p}'\n" for p in parts))
subprocess.run(["ffmpeg","-loglevel","error","-y","-f","concat","-safe","0","-i","list.txt","-ar","22050","-ac","1","conv.wav"],check=True)
subprocess.run(["ffmpeg","-loglevel","error","-y","-i","conv.wav","-af","loudnorm","-b:a","96k","שיחה_על_בינה_מלאכותית.mp3"],check=True)
open("תמליל_מקור.txt","w",encoding="utf-8-sig").write(
  "תמליל המקור של קטע האודיו (להשוואה עם התמלול שהמערכת תפיק)\nמשתתפים: רונית, אבי, מיכל, דני\n\n" + "\n\n".join(script) + "\n")
print(f"{t:.0f} seconds"); print("\n".join(script))
