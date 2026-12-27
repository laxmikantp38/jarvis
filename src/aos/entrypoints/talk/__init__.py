"""The talking process: microphone, wake word, live talk, speaker and camera, on their own.

The service starts it, speaks to it over its own pipe and starts it again if it stops. It runs at
a raised priority, so a reel being drawn or a stuck step can never make the talk stutter.
"""
