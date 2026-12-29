#!/usr/bin/env python3
"""Whole request forms (KTD13): what a successful command may prove."""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wisp.actloop.command_forms import command_misfit

PROVES = (
    ("delete report.txt", "rm report.txt"),
    ("Please delete the file notes.txt.", "rm notes.txt"),
    ("delete the file called notes", "rm notes"),
    ("make an empty file x.log in the logs folder", "touch logs/x.log"),
    ("show the last 10 lines of app.log", "tail app.log"),
    ("remove report.txt from the backup folder", "rm backup/report.txt"),
    ("delete report.txt in this folder", "rm report.txt"),
    ("delete the folder build", "rm -r build"),
    ("remove the directory called old-logs", "rmdir old-logs/"),
    ("make a folder called reports", "mkdir reports"),
    ("create a new directory named q3 in the reports folder",
     "mkdir reports/q3"),
    ("make an empty file called notes.txt", "touch notes.txt"),
    ("create a file named todo", "touch todo"),
    ("copy new.conf to app.conf", "cp new.conf app.conf"),
    ("copy a.txt to the backup folder", "cp a.txt backup/"),
    ("move a.txt into the archive folder", "mv a.txt archive/"),
    ("rename draft.txt to final.txt", "mv draft.txt final.txt"),
    ("rename a.txt in the docs folder to b.txt", "mv docs/a.txt docs/b.txt"),
    ("rename docs/a.txt to b.txt", "mv docs/a.txt docs/b.txt"),
    ("rename docs/a.txt to docs/b.txt", "mv docs/a.txt docs/b.txt"),
    ("show me the contents of a.txt", "cat a.txt"),
    ("read a.txt in the terminal", "cat a.txt"),
    ("what's in config.toml?", "cat config.toml"),
    ('show "My Notes.txt"', 'cat "My Notes.txt"'),
    ("show the first 3 lines of a.txt", "head -n 3 a.txt"),
    ("print the last five lines of app.log", "tail -n5 app.log"),
    ("show the first line of a.txt", "head -1 a.txt"),
    ("count the lines in a.txt", "wc -l a.txt"),
    ("count the number of words in essay.md", "wc -w essay.md"),
    ("how many characters are in a.txt?", "wc -m a.txt"),
    ("how many bytes does a.txt have", "wc -c a.txt"),
    ("search notes.txt for the word budget", "grep budget notes.txt"),
    ('find "to do" in notes.txt', 'grep -n "to do" notes.txt'),
    ("list the files", "ls"),
    ("show me all the files in this folder", "ls -a"),
    ("list the files in the docs folder", "ls docs/"),
    ("where am I?", "pwd"),
    ("what's the current directory", "pwd"),
    ("what time is it?", "date"),
    ("what is today's date", "date"),
    ("who am i", "whoami"),
    ("hey wisp, can you run git status please", "git status"),
    ("execute `ls -la`", None),
    ("run 'df -h' for me", "df -h"),
    ("in the terminal, list the files", "ls"),
)

REVIEWED = (
    ("rename a.txt in the docs folder to b.txt", "mv docs/a.txt b.txt"),
    ("rename docs/a.txt to b.txt", "mv docs/a.txt b.txt"),
    ("how many words are in report.docx", "wc -w report.docx"),
    ("search report.pdf for the word budget", "grep budget report.pdf"),
    ("show the last 5 lines of report.pdf", "tail -n 5 report.pdf"),
    ("copy a.txt into notes.md", "cp a.txt notes.md"),
    ("make a folder called foo", "mkdir foo\u00a0"),
    ("delete report.txt from the backup folder", "rm -r backup report.txt"),
    ("copy new.conf to app.conf", "cp app.conf new.conf"),
    ("rename draft.txt to final.txt", "mv final.txt draft.txt"),
    ("merge main into feature with git", "git merge feature"),
    ("remove duplicates from names.txt", "rm names.txt"),
    ("remove the header row from data.csv", "rm data.csv"),
    ("delete the trailing whitespace in main.py", "rm main.py"),
    ("remove the execute permission from run.sh", "rm run.sh"),
    ("delete the backup of notes.txt", "rm notes.txt"),
    ("install ripgrep with apt", "apt install"),
    ("revert the git commit", "git commit"),
    ("reset the git branch to main", "git branch main"),
    ("upgrade docker", "docker"),
    ("create a file called notes.txt with hello", "touch notes.txt"),
    ("make a script called run.sh that prints hello", "touch run.sh"),
    ("count the folders here", "ls | wc -l"),
    ("count the hidden files", "ls | wc -l"),
    ("delete a.txt on the server", "rm a.txt"),
)

NEAR_MISSES = (
    ("delete report.txt from the backup folder", "rm report.txt"),
    ("delete report.txt", "rm backup/report.txt"),
    ("delete report.txt", "rm -f report.txt"),
    ("delete report.txt", "rm report.txt notes.txt"),
    ("delete report.txt", "rm -r report.txt"),
    ("delete a.txt and b.txt", "rm a.txt"),
    ("do not delete a.txt", "rm a.txt"),
    ("delete a.txt if it is empty", "rm a.txt"),
    ("delete a.txt and then list the files", "rm a.txt"),
    ("delete the logs", "rm logs"),
    ("delete the file history", "rm history"),
    ("delete the folder contents", "rm -r contents"),
    ("create a file list", "touch list"),
    ("print report.pdf", "cat report.pdf"),
    ("show photo.jpg", "cat photo.jpg"),
    ("print a.txt", "cat a.txt"),
    ("search a.txt for the word -v", "grep -v a.txt"),
    ("show the first 3 lines of a.txt", "head a.txt"),
    ("delete everything", "rm everything"),
    ("delete the old folder", "rm -r old"),
    ("delete the folder build", "rm -r build dist"),
    ("delete the file a.txt from the trash on my phone", "rm a.txt"),
    ("make a folder called reports", "touch reports"),
    ("make a folder called reports", "mkdir Reports"),
    ("make a folder called reports", "mkdir -p reports"),
    ("make a folder called reports on the desktop", "mkdir reports"),
    ("make folders called a and b", "mkdir a"),
    ("make an empty file called x.txt", "mkdir x.txt"),
    ("copy a.txt to b.txt", "mv a.txt b.txt"),
    ("copy a.txt to b.txt", "cp -n a.txt b.txt"),
    ("copy a.txt to the backup folder", "cp a.txt backup"),
    ("copy a.txt to backup", "cp a.txt backup"),
    ("copy the first line of a.txt to b.txt", "cp a.txt b.txt"),
    ("move a.txt to b.txt", "cp a.txt b.txt"),
    ("move a.txt into the archive folder", "mv archive/ a.txt"),
    ("rename draft.txt to final.txt", "cp draft.txt final.txt"),
    ("show a.txt and b.txt", "cat a.txt"),
    ("show a.txt", "cat b.txt"),
    ("show the first 3 lines of a.txt", "head -n 2 a.txt"),
    ("show the first 3 lines of a.txt", "tail -n 3 a.txt"),
    ("show the last 3 lines of a.txt", "head -n 3 a.txt"),
    ("show the third line of a.txt", "cat a.txt"),
    ("count the lines in a.txt", "cat a.txt"),
    ("count the lines in a.txt", "wc -w a.txt"),
    ("count the errors in a.txt", "wc -l a.txt"),
    ("count the blank lines in a.txt", "wc -l a.txt"),
    ("search a.txt for the word invoice", "grep word a.txt"),
    ("search a.txt for the word invoice", "grep -v invoice a.txt"),
    ("search a.txt for the word invoice", "grep invoice b.txt"),
    ("search for typos in a.txt", "grep typos a.txt"),
    ("find duplicates in names.txt", "grep duplicates names.txt"),
    ("list the files in the docs folder", "ls"),
    ("list the files in the docs folder", "ls docs"),
    ("list all the files", "ls"),
    ("list the running processes", "ls"),
    ("list the largest files", "ls"),
    ("where is my report", "pwd"),
    ("what is in the current folder", "pwd"),
    ("what is the due date", "date"),
    ("what time is it in Tokyo", "date"),
    ("set the date", "date"),
    ("who am i meeting", "whoami"),
    ("run git status", "git push"),
    ("run git status", "git status -s"),
    ("run git status and push", "git status"),
    ("run the tests", "pytest"),
    ("run echo done", "echo done"),
    ("run true", "true"),
    ("how do I run rm a.txt", "rm a.txt"),
    ("do not run rm a.txt", "rm a.txt"),
    ("run rm a.txt on the server", "rm a.txt"),
    ("delete the draft", "echo done"),
    ("delete the draft", "rm draft.txt"),
    ("delete a.txt", "sudo rm a.txt"),
    ("delete a.txt", "rm a.txt; true"),
    ("delete a.txt", "rm a.txt || true"),
    ("delete a.txt", "rm a.txt &"),
    ("delete a.txt", "rm a.txt\ntrue"),
    ("delete a.txt", "rm a.txt 2>/dev/null"),
    ("delete a.txt", "rm $(cat a.txt)"),
    ("read a.txt", "cat a.txt | head"),
)


class Forms(unittest.TestCase):
    def test_requests_that_a_command_does(self):
        for request, line in PROVES:
            line = line or "ls -la"
            with self.subTest(request=request, line=line):
                self.assertEqual(command_misfit(line, request), "")

    def test_reviewed_false_dones_and_near_misses(self):
        for request, line in REVIEWED + NEAR_MISSES:
            with self.subTest(request=request, line=line):
                self.assertNotEqual(command_misfit(line, request), "")

    def test_any_unknown_word_anywhere_is_unproven(self):
        for request, line in PROVES:
            if request.startswith(("run ", "execute ")) or " run " in request:
                continue
            line = line or "ls -la"
            words = request.split()
            for i in range(len(words) + 1):
                changed = " ".join([*words[:i], "zorbly", *words[i:]])
                with self.subTest(changed=changed):
                    self.assertNotEqual(command_misfit(line, changed), "")

    def test_a_run_request_with_an_added_word_is_unproven(self):
        for i in range(4):
            words = "run git status".split()
            words.insert(i, "zorbly")
            with self.subTest(words=words):
                self.assertNotEqual(
                    command_misfit("git status", " ".join(words)), "")

    def test_the_task_and_the_users_words_must_both_ask_for_it(self):
        self.assertEqual(command_misfit("rm a.txt",
                                        "delete a.txt\nplease delete a.txt"),
                         "")
        self.assertNotEqual(command_misfit(
            "rm a.txt", "delete a.txt\nclean up the old notes"), "")


if __name__ == "__main__":
    unittest.main()
