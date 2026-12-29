"""Starts the Sandbox with the camera installed."""
import sys; sys.path[:0]=["tools","."]; sys.stdout.reconfigure(line_buffering=True)
import modkit,sandbox
g=modkit.Game(); r=sandbox.Run(g,"hero_haze"); r.start(); print("ready",r.wait(print),"pid",r.pid)
