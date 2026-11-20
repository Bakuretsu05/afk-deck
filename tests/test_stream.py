import json
import unittest

from deck import stream


def line(obj):
    return json.dumps(obj)


def tool(name, **inp):
    return line({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}})


LINES = [
    line({"type": "system", "subtype": "init", "session_id": "abc-1"}),
    "not json at all",
    line({"type": "assistant", "message": {"content": [{"type": "text", "text": "working"}]}}),
    line({"type": "result", "subtype": "success", "is_error": False, "result": "first reply"}),
    line({"type": "result", "subtype": "success", "is_error": False, "result": "Built 07: added hello.txt."}),
]


class ReadStream(unittest.TestCase):
    def test_final_reply_is_the_last_result_line(self):
        s = stream.read_stream(LINES)
        self.assertEqual(s.reply, "Built 07: added hello.txt.")
        self.assertFalse(s.is_error)
        self.assertEqual(s.session_id, "abc-1")

    def test_no_result_line_means_no_reply(self):
        s = stream.read_stream(LINES[:3])
        self.assertIsNone(s.reply)

    def test_error_result_is_an_error(self):
        s = stream.read_stream(LINES[:1] + [line({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "boom"})])
        self.assertTrue(s.is_error)
        self.assertEqual(s.reply, "boom")


# A made-up session: reads, edits, commits once early, reviews, clicks, commits again, then reads more.
SESSION = [
    line({"type": "system", "subtype": "init", "session_id": "s-1"}),
    tool("Read", file_path="C:\\ws\\tickets\\07-a.md"),
    tool("Bash", command="git log --oneline -5", description="Show recent commits"),
    tool("Grep", pattern="def main", path="src"),
    tool("Edit", file_path="C:\\ws\\src\\a.py", old_string="x", new_string="y"),
    tool("Read", file_path="C:\\ws\\src\\b.py"),
    tool("Skill", skill="code-review", args="since HEAD~1"),
    tool("Edit", file_path="C:\\ws\\src\\a.py", old_string="y", new_string="z"),
    tool("mcp__claude-in-chrome__navigate", url="http://127.0.0.1:8766", tabId=1),
    tool("PowerShell", command="git add src\\a.py; git commit -F msg.txt"),
    tool("Write", file_path="C:\\ws\\src\\c.py", content="later"),
    tool("Skill", skill="code-review"),
    tool("Read", file_path="C:\\ws\\README.md"),
]


def stages_of(lines):
    """Each stage the reader moves to, in the order it moved."""
    s = stream.Stream()
    seen = [s.stage]
    for raw in lines:
        stream.read_line(s, raw)
        if seen[-1] != s.stage:
            seen.append(s.stage)
    return seen


class Stages(unittest.TestCase):
    def test_a_session_starts_reading(self):
        self.assertEqual(stream.Stream().stage, "Reading")

    def test_the_stages_come_out_in_order(self):
        self.assertEqual(stages_of(SESSION), ["Reading", "Building", "Reviewing", "Clicking", "Committing"])

    def test_the_stage_never_goes_back(self):
        # An edit, a review and a read after the commit leave it Committing.
        self.assertEqual(stream.read_stream(SESSION).stage, "Committing")

    def test_a_skipped_stage_is_passed_over(self):
        # No review and no browser: Building goes straight to Committing.
        lines = [tool("Write", file_path="a.txt", content="a"),
                 tool("Bash", command='git -C "C:/my ws" commit -F msg.txt', description="Commit")]
        self.assertEqual(stages_of(lines), ["Reading", "Building", "Committing"])

    def test_a_commit_first_skips_the_stages_before_it(self):
        lines = [tool("Bash", command="git commit -m x"), tool("Edit", file_path="a.py"),
                 tool("mcp__claude-in-chrome__computer", action="screenshot")]
        self.assertEqual(stages_of(lines), ["Reading", "Committing"])

    def test_a_namespaced_code_review_skill_is_reviewing(self):
        self.assertEqual(stream.read_stream([tool("Skill", skill="anthropic-skills:code-review")]).stage, "Reviewing")

    def test_git_commands_that_only_name_a_commit_are_not_committing(self):
        lines = [tool("Bash", command="git log --format=%H -1 HEAD"), tool("Bash", command="git show HEAD --stat"),
                 tool("Bash", command='echo "commit later"')]
        self.assertEqual(stream.read_stream(lines).stage, "Reading")

    def test_other_skills_and_tools_stay_where_they_are(self):
        lines = [tool("Skill", skill="tdd"), tool("ToolSearch", query="select:mcp__claude-in-chrome__navigate"),
                 tool("NotebookEdit", notebook_path="n.ipynb", new_source="x")]
        self.assertEqual(stages_of(lines), ["Reading", "Building"])

    def test_stage_is_the_rank_order_of_the_design(self):
        self.assertEqual(stream.STAGES, ("Reading", "Building", "Reviewing", "Clicking", "Committing", "Checks"))


class LatestTool(unittest.TestCase):
    def tool_after(self, raw):
        s = stream.Stream()
        stream.read_line(s, raw)
        return s.tool

    def test_no_tool_yet(self):
        self.assertIsNone(stream.read_stream(LINES).tool)

    def test_the_description_comes_before_the_command(self):
        self.assertEqual(self.tool_after(tool("Bash", command="git log --oneline -5", description="Show recent commits")),
                         {"name": "Bash", "text": "Show recent commits"})

    def test_a_command_with_no_description(self):
        self.assertEqual(self.tool_after(tool("PowerShell", command="git status --short")),
                         {"name": "PowerShell", "text": "git status --short"})

    def test_a_file(self):
        self.assertEqual(self.tool_after(tool("Edit", file_path="C:\\ws\\src\\a.py", old_string="x", new_string="y")),
                         {"name": "Edit", "text": "C:\\ws\\src\\a.py"})
        self.assertEqual(self.tool_after(tool("NotebookEdit", notebook_path="n.ipynb"))["text"], "n.ipynb")

    def test_a_chrome_tool_is_named_by_its_last_part(self):
        self.assertEqual(self.tool_after(tool("mcp__claude-in-chrome__navigate", url="http://127.0.0.1:8766")),
                         {"name": "navigate", "text": "http://127.0.0.1:8766"})

    def test_other_inputs(self):
        self.assertEqual(self.tool_after(tool("Grep", pattern="def main", path="src"))["text"], "def main")
        self.assertEqual(self.tool_after(tool("Skill", skill="code-review"))["text"], "code-review")
        self.assertEqual(self.tool_after(tool("TodoWrite", todos=[]))["text"], "")

    def test_a_long_command_keeps_its_first_line_cut_short(self):
        got = self.tool_after(tool("Bash", command="python -c 'x'\n" + "y" * 50))["text"]
        self.assertEqual(got, "python -c 'x'")
        self.assertEqual(len(self.tool_after(tool("Bash", command="z" * 1000))["text"]), stream.TOOL_TEXT)

    def test_the_latest_is_the_last_tool_called(self):
        self.assertEqual(stream.read_stream(SESSION).tool, {"name": "Read", "text": "C:\\ws\\README.md"})

    def test_a_message_with_two_tools_keeps_the_second(self):
        raw = line({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "name": "Read", "input": {"file_path": "a"}},
            {"type": "text", "text": "and"},
            {"type": "tool_use", "name": "Read", "input": {"file_path": "b"}}]}})
        self.assertEqual(self.tool_after(raw)["text"], "b")


if __name__ == "__main__":
    unittest.main()
