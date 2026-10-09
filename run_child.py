import os
import subprocess

env = os.environ.copy()
for k in [
    "HERMES_KANBAN_TASK",
    "HERMES_KANBAN_RUN_ID",
    "HERMES_KANBAN_GOAL_MODE",
    "HERMES_KANBAN_GOAL_MAX_TURNS",
    "HERMES_SESSION_ID",
]:
    env.pop(k, None)
cmd = [
    "hermes",
    "chat",
    "--provider",
    "gemini",
    "--model",
    "gemini-3.1-pro-preview",
    "--reasoning",
    "medium",
    "--max-turns",
    "250",
    "--run-budget",
    "3600",
    "--toolsets",
    "file,terminal,code_execution,skills,web",
    "--skills",
    "test-driven-development",
    "--source",
    "tool",
    "--oneshot",
    "--format",
    "stream-json",
    "--query-file",
    "/Users/johan/Documents/moneybot/aegis_desk/work-packet.txt",
]
# We write output to child_output.log to read later
with open("/Users/johan/Documents/moneybot/aegis_desk/child_output.log", "w") as f:
    subprocess.run(cmd, env=env, stdout=f, stderr=subprocess.STDOUT)
