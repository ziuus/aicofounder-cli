"""Real local fake executable tests; never run an authenticated CLI."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

HAS_TUI = all(importlib.util.find_spec(name) is not None for name in ("textual","rich","groq","ddgs"))
@unittest.skipUnless(HAS_TUI and os.name == "posix", "optional TUI and POSIX subprocess")
class CodingCLITests(unittest.TestCase):
    def setUp(self):
        import agent_manager as m
        self.m=m
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.bin=Path(directory.name)
        marker = "test-only-" + uuid.uuid4().hex
        env=patch.dict(os.environ,{
            "PATH":str(self.bin)+":/usr/bin:/bin",
            "HOME":str(self.bin),
            "AICOFOUNDER_CLAUDE_CONSENT":m.CLI_OPT_IN,
            "AICOFOUNDER_CODEX_CONSENT":m.CLI_OPT_IN,
            **{prefix + suffix: marker for prefix, suffix in (
                ("GROQ", "_API_KEY"), ("ANTHROPIC", "_API_KEY"),
                ("OPENAI", "_API_KEY"), ("CLAUDE_CODE", "_OAUTH_TOKEN"))},
            "LD_PRELOAD":"fixture-not-forwarded","NODE_OPTIONS":"fixture-not-forwarded"},clear=True)
        env.start();self.addCleanup(env.stop)
        policies=patch.object(m,"managed_cli_policy_detected",return_value=False)
        policies.start();self.addCleanup(policies.stop)

    def make_cli(self,name,mode="ok"):
        path=self.bin/name
        path.write_text("#!"+sys.executable+"\n"+f"MODE={mode!r}\nNAME={name!r}\n"+'''import json,os,sys,time
a=sys.argv[1:]
if a==["--version"]:
    print("2.1.352 (Claude Code)" if NAME=="claude" else "codex-cli 0.172.0")
    sys.exit(0)
if a==["auth","status"]:
    print(json.dumps({"loggedIn":True,"authMethod":"api_key" if MODE=="wrong_auth" else "claude.ai"}))
    sys.exit(0)
assert not os.listdir(".")
assert set(os.environ) <= {"HOME","PATH","LANG","TERM","NO_COLOR","CI","LC_CTYPE"}
assert not any(value.startswith("test-only-") for value in os.environ.values())
p=sys.stdin.read()
assert "Fictional" in p and "Fictional" not in str(a)
assert "--dangerously-skip-permissions" not in a and "--dangerously-bypass-approvals-and-sandbox" not in a
if NAME=="claude":
    for flag in ["--restricted","--safe-mode","--strict-mcp-config","--no-session-persistence","--permission-prompts","--tools","--disallowedTools","--no-chrome"]:
        assert flag in a
    assert a[a.index("--tools")+1]=="" and a[a.index("--permission-prompts")+1]=="none"
else:
    for flag in ["--ephemeral","--ignore-user-config","--ignore-rules","--skip-git-repo-check","--strict-config","shell_tool","unified_exec","hooks","apps","plugins","remote_plugin","view_image","multi_agent","fast_mode"]:
        assert flag in a
    assert a[a.index("--sandbox")+1]=="read-only" and a[a.index("-a")+1]=="never"
if MODE=="timeout": time.sleep(7)
if MODE=="oversize": print("x"*200000);sys.exit(0)
if MODE=="exit": print("synthetic error with private detail",file=sys.stderr);sys.exit(1)
if MODE=="malformed": print("not JSON");sys.exit(0)
if NAME=="claude":
    print(json.dumps({"type":"result","subtype":"success","is_error":False,"result":"Fictional advisory","permission_denials":[1] if MODE=="tool" else []}))
else:
    print(json.dumps({"type":"thread.started","thread_id":"fictional"}))
    print(json.dumps({"type":"item.completed","item":{"type":"command_execution" if MODE=="tool" else "agent_message","text":"Fictional advisory"}}))
    if MODE!="partial": print(json.dumps({"type":"turn.completed","usage":{}}))
''')
        path.chmod(0o700)
        return path

    def test_actual_fake_process_success_both(self):
        for name in ("claude","codex"):
            self.make_cli(name)
            manager=self.m.VentureAgentManager()
            manager.set_engine(name)
            self.assertIn("connection not verified",manager.provider_status())
            report=manager.current_engine.find_ideas("Fictional","fictional")
            self.assertIn("Fictional advisory",report)
            self.assertIn("response received",manager.provider_status())
            manager.set_engine("offline")
            self.assertIn("Offline",manager.provider_status())

    def test_unavailable_and_confirmation_denial(self):
        self.make_cli("claude")
        os.environ.pop("AICOFOUNDER_CLAUDE_CONSENT")
        manager=self.m.VentureAgentManager("claude")
        self.assertIn("confirmation",manager.provider_status())
        with self.assertRaises(self.m.ProviderError): _=manager.current_engine
        for name in ("antigravity","opencode"):
            with self.assertRaises(self.m.ProviderError): manager.set_engine(name)
        self.assertEqual(manager.selected_engine,"claude")

    def test_fake_process_failure_modes(self):
        for name, mode in (("claude","wrong_auth"),("claude","malformed"),("claude","tool"),
                           ("codex","tool"),("codex","partial"),("codex","exit"),("codex","oversize"),
                           ("codex","timeout")):
            with self.subTest(name=name,mode=mode):
                self.make_cli(name,mode)
                engine=self.m.CodingCLIEngine(name,enabled=True)
                engine.TIMEOUT=1
                with self.assertRaises(self.m.ProviderError) as exc:
                    engine.find_ideas("Fictional","fictional")
                self.assertNotIn("private detail",str(exc.exception))
                self.assertFalse(engine.response_verified)

    def test_advisory_never_passes_project_path_or_browses(self):
        self.make_cli("codex")
        engine=self.m.CodingCLIEngine("codex",enabled=True)
        with patch.object(self.m,"managed_cli_policy_detected",return_value=True), patch.object(engine,"_run",side_effect=AssertionError("must not run")):
            with self.assertRaisesRegex(self.m.ProviderError,"Managed CLI"):engine.find_ideas("Fictional","fixture")
        with patch.object(engine,"_run",side_effect=AssertionError("must not run")):
            for op,args in ((engine.perform_research,("query",)),
                            (engine.analyze_codebase,("/synthetic/private",)),
                            (engine.find_ideas,("x"*5000,"too large"))):
                with self.assertRaises(self.m.ProviderError):op(*args)
