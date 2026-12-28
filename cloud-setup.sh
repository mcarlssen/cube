#!/bin/bash
# Setup script for a Claude Code cloud environment. Its sessions tell ntfy.sh when they start and stop
# waiting for you, and claude.py shows that on the cube. Replace TOPIC-GOES-HERE with your own topic.
mkdir -p ~/.claude
cat > ~/.claude/cube-hook.sh <<'EOF'
#!/bin/sh
# Sends only a scrambled session ID and "waiting" or "over". Always succeeds, so it can't disturb the session.
flag=~/.claude/cube-waiting word=$1
[ "$word" != over ] || [ -e $flag ] || exit 0
input=$(cat)
field() { printf '%s' "$input" | jq -r "$1" 2>/dev/null; }
if [ "$word" = stop ]; then
  # ponytail: a question in the last paragraph means waiting. Misses "Press Save"; hooks can't see more.
  last=$(field '.last_assistant_message // "" | sub("\\s+$"; "") | split("\n\n") | last // ""')
  case $last in *\?*) word=waiting ;; *) word=over ;; esac
fi
send() {
  id=$(field .session_id | sha256sum | cut -c1-12)
  curl -sf -m 5 -d "$id $word" https://ntfy.sh/TOPIC-GOES-HERE >/dev/null 2>&1
}
if [ "$word" = waiting ]; then
  [ -e $flag ] || { send && touch $flag; }
elif [ -e $flag ] && [ -z "$(field '.agent_id // empty')" ]; then  # a subagent's work isn't your answer
  send && rm -f $flag
fi
exit 0
EOF
[ -s ~/.claude/settings.json ] || echo '{}' > ~/.claude/settings.json
grep -q cube-hook ~/.claude/settings.json || {
  jq 'def run($word): [{hooks: [{type: "command", command: "sh ~/.claude/cube-hook.sh \($word)", timeout: 15}]}];
    reduce ("UserPromptSubmit", "PostToolUse", "PostToolUseFailure", "SessionEnd") as $event
      (.; .hooks[$event] += run("over"))
    | .hooks.PermissionRequest += run("waiting") | .hooks.Stop += run("stop")
    | .hooks.PreToolUse += (run("waiting") | .[0].matcher = "AskUserQuestion|ExitPlanMode")
  ' ~/.claude/settings.json > /tmp/cube-settings.json && mv /tmp/cube-settings.json ~/.claude/settings.json
}
