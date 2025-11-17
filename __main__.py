"""
Taskmaster module entry point.

This allows running taskmaster as a module:
    python -m taskmaster -f config.yaml
"""

from taskmaster import main

if __name__ == "__main__":
    # The main function is already executable via taskmaster.py
    # This __main__.py ensures module execution works correctly
    import sys
    import os
    
    # Adjust path if needed for module imports
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    
    # Import and run - the actual execution is in taskmaster.py's __main__ block
    import taskmaster
