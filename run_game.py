"""Start Aim Coach.  Options:  --novsync (uncapped frame rate)   --selftest (start, show the menu, exit)"""
import sys

from aim_coach.app import main

if __name__ == "__main__":
    main(sys.argv[1:])
