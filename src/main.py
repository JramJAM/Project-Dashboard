"""Desktop and isolated Git worker entry points."""

import sys

if __name__ == "__main__":
    if sys.argv[1:] == ["--git-worker"]:
        from dashboard.git_status import git_worker

        raise SystemExit(git_worker())

    from dashboard.window import main

    raise SystemExit(main())
