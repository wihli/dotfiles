[credential "https://github.com"]
	# Reset the inherited helper list so the notice runs before Keychain.
	helper =
	helper = "!f() { if test \"$1\" = get; then \"$HOME/.local/bin/github-credential-notice\" </dev/null >&2; fi; exec git credential-osxkeychain \"$@\"; }; f"
