import os
import shutil

for root, dirs, files in os.walk(".", topdown=False):
    for d in dirs:
        if d == "migrations" or d == "__pycache__":
            shutil.rmtree(os.path.join(root, d))

print("All migrations and __pycache__ folders deleted.")
