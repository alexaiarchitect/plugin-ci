# plugin-ci fixture plugin

This is a deliberately tiny Claude Code plugin that exists only so the plugin-ci self-test workflow
has something real to check. It ships one skill (`hello`, which greets the user), one harmless
SessionStart hook that reads and discards its input and exits 0, and one pytest file. Do not install
it; it does nothing useful. It must keep passing `claude plugin validate --strict`.
