"""Step 1: your first Claude API call.

Run:  .venv/bin/python step1_hello.py
"""
import anthropic

# The client finds your login automatically (from `ant auth login`).
# You never paste a key into the code.
client = anthropic.Anthropic()

# One request = one question to Claude, one answer back.
response = client.messages.create(
    model="claude-opus-5-5",   # which Claude model to use
    max_tokens=1000,           # the longest answer we allow
    messages=[
        {"role": "user", "content": "In one sentence, what does a data analyst do?"}
    ],
)

# The answer comes back as a list of "blocks". We print only the text blocks.
for block in response.content:
    if block.type == "text":
        print(block.text)

# How much this call used (you pay per token, a tiny fraction of a cent here).
print("\nTokens in:", response.usage.input_tokens, "| tokens out:", response.usage.output_tokens)
