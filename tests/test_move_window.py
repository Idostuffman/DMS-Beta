"""The questions at the first start of an installed studio."""
import os, sys, tempfile, shutil
from pathlib import Path
R = Path(__file__).resolve().parents[1]
T = Path(tempfile.mkdtemp(prefix="dms_movewin_"))
os.environ["DMS_HOME"] = str(T / "home")
sys.path[:0] = [str(R), str(R / "tools")]
from PySide6.QtWidgets import QApplication
app = QApplication([])
from app import mod_core as core, move_window
from tools import move_in, places
ok = lambda n, g, m="": print("PASS" if g else "FAIL", n, "" if g else m)
old = T / "old"
(old / "projects").mkdir(parents=True); (old / "DeadlockTauntStudio.pyw").write_text("x"); (old / "projects/One.json").write_text('{"name":"One"}')
asked, told, answer = [], [], [""]
core.ask = lambda _p, title, text, options: (asked.append(text), answer[0])[1]
core.tell = lambda _p, title, text: told.append(text)
core.show_error = lambda _p, exc: told.append("ERROR " + str(exc))
move_in.find = lambda limit=4.0: old
move_window.ask_once()
ok("cancel asks again next time", len(asked) == 1 and not move_in.done_file().exists(), asked)
ok("the text names the folder", str(old) in asked[0] and "one mod" in asked[0] and "\\n" not in asked[0] and "{" not in asked[0], asked)
answer[0] = "copy"; move_window.ask_once()
ok("copied and said so", (places.HOME / "projects/One.json").is_file() and told[0].startswith("1 mod was copied. "), told)
n = len(asked); move_window.ask_once()
ok("not asked again", len(asked) == n)
move_window.bring(None, old); ok("again: nothing new", told[-1].startswith("Everything from there was here already."), told)
ok("a wrong folder is explained", move_window.bring(None, T) is False and told[-1].startswith("ERROR There is no older studio"), told)
shutil.rmtree(places.HOME); places.prepare(); move_in.find = lambda limit=4.0: None; n = len(asked); move_window.ask_once()
ok("nothing found: no question", len(asked) == n and move_in.done_file().is_file())
shutil.rmtree(T, ignore_errors=True)
