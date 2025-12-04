# Compatibility patch for Python 3.12 multiprocessing issue
import sys
import threading

# Compatibility patch for Python 3.12 multiprocessing issue
if sys.version_info >= (3, 12):
    # Define a getter for _recursion_count if it doesn't exist
    # This directly provides the attribute that multiprocessing expects
    # on RLock objects for Python 3.12 compatibility.
    def get_recursion_count(self):
        return getattr(self, '__recursion_count', 0)
    threading.RLock._recursion_count = property(get_recursion_count)

import os
from dotenv import load_dotenv

# load env first thing
load_dotenv()

# Import the Flask app
from src.api import app


if __name__ == "__main__":
    # Run the Flask app directly
    app.run(debug=True, port=5000)
