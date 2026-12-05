"""The voice that lives inside the service: wake word, Gemini Live conversation, team tools.

Started by the service host when `[voice_app] enabled` is true, and imported only then. It
uses the PC's own mic and speaker, and reaches the team only through the service's local HTTP
API, so permissions, approvals, the activity log and the power switch all still apply. The
header mic icon mutes it (the mic stream is then closed). Nothing here runs a local AI model.
"""
