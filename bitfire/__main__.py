import sys

if len(sys.argv) > 1 and sys.argv[1] == "cli":
    from bitfire.cli import main as cli_main

    sys.exit(cli_main(sys.argv[2:]))

from bitfire.gui.app import main

sys.exit(main())
