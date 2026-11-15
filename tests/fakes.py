"""Test double for LlamaClient: returns scripted JSON replies and records calls."""


class FakeClient:
    def __init__(self, replies=None, reply_fn=None, finish="stop"):
        self.replies = list(replies or [])
        self.reply_fn = reply_fn
        self.calls = []  # list of (messages, schema, think)
        self.totals = {"prompt": 0, "gen": 0, "calls": 0}
        self.last_profile = "quality"
        self.last_note = "fake"
        self.finish = finish

    def chat_json(self, messages, schema, think, max_tokens=16000):
        self.calls.append((messages, schema, think))
        self.totals["prompt"] += 10
        self.totals["gen"] += 1
        self.totals["calls"] += 1
        data = self.reply_fn(messages) if self.reply_fn else self.replies.pop(0)

        class R:
            finish = self.finish
            prompt_tokens = 10
            gen_tokens = 1

        return data, R()

    def all_text(self):
        return "\n".join(m["content"] for msgs, _, _ in self.calls for m in msgs)
