# What the old shell script did, without a shell.
import pathlib, time

while True:
    pathlib.Path("/tmp/heartbeat").write_text(time.ctime())
    time.sleep(5)
