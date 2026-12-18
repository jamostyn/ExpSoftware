"""Finding, downloading and checking a newer release, with made-up release data and local files."""

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from student_organizer import release_update as ru
from student_organizer import web
from student_organizer.updates import UpdateError
from tests.helpers import PROJECT_ROOT, TempFolderCase


def fake_release(tag="v0.2.0", body="- Fix a thing\n- Add a thing", data=b"program bytes",
                 names=(ru.MAC_ASSET, ru.WINDOWS_ASSET)):
    assets = []
    for name in names:
        assets.append({"name": name, "size": len(data),
                       "browser_download_url": f"https://github.com/x/y/releases/download/{tag}/{name}"})
        assets.append({"name": name + ru.CHECKSUM_SUFFIX, "size": 70,
                       "browser_download_url": f"https://github.com/x/y/releases/download/{tag}/{name}.sha256"})
    return {"tag_name": tag, "body": body, "assets": assets}


class Versions(unittest.TestCase):
    def test_versions_compare_as_numbers_not_text(self):
        """Catches: 0.10.0 looking older than 0.9.0 (text order), an equal version offered
        again, or a beta tag being taken for a release."""
        self.assertTrue(ru.is_newer("0.10.0", "0.9.0"))
        self.assertTrue(ru.is_newer("v1.0.0", "0.99.99"))
        self.assertFalse(ru.is_newer("0.2.0", "0.2.0"))
        self.assertFalse(ru.is_newer("0.1.9", "0.2.0"))
        with self.assertRaises(ValueError):
            ru.parse_version("v1.0.0-beta")

    def test_each_system_gets_its_own_file_and_unsupported_ones_say_so(self):
        """Catches: a Mac downloading the Windows program, or an Intel Mac being offered a
        build that can't run on it."""
        self.assertEqual(ru.asset_name(is_mac=True, is_win=False, machine="arm64"), ru.MAC_ASSET)
        self.assertEqual(ru.asset_name(is_mac=False, is_win=True, machine="AMD64"), ru.WINDOWS_ASSET)
        with self.assertRaisesRegex(UpdateError, "Apple chip"):
            ru.asset_name(is_mac=True, is_win=False, machine="x86_64")
        with self.assertRaises(UpdateError):
            ru.asset_name(is_mac=False, is_win=False)


class ReadingGitHub(unittest.TestCase):
    def test_release_data_becomes_what_the_app_needs(self):
        """Catches: the wrong file or checksum being picked, or release notes showing as raw
        markdown."""
        release = ru.release_from_api(fake_release(), ru.WINDOWS_ASSET)
        self.assertEqual(release.version, "0.2.0")
        self.assertEqual(release.news, ["Fix a thing", "Add a thing"])
        self.assertTrue(release.asset_url.endswith(ru.WINDOWS_ASSET))
        self.assertTrue(release.checksum_url.endswith(ru.WINDOWS_ASSET + ".sha256"))

    def test_a_release_missing_this_systems_file_is_refused_in_plain_words(self):
        """Catches: a crash (KeyError) when a release was published without every file."""
        with self.assertRaisesRegex(UpdateError, "missing a file"):
            ru.release_from_api(fake_release(names=(ru.MAC_ASSET,)), ru.WINDOWS_ASSET)
        with self.assertRaisesRegex(UpdateError, "missing a file"):
            ru.release_from_api({"tag_name": "nightly", "assets": []}, ru.MAC_ASSET)

    def test_no_release_yet_and_already_newest_both_mean_no_update(self):
        """Catches: an error shown to the user before anything was ever published, or the
        newest version being offered to itself."""
        self.assertIsNone(ru.newer_release("0.1.0", ru.MAC_ASSET, fetch=lambda url: None))
        self.assertIsNone(ru.newer_release("0.2.0", ru.MAC_ASSET, fetch=lambda url: fake_release()))
        found = ru.newer_release("0.1.0", ru.MAC_ASSET, fetch=lambda url: fake_release())
        self.assertEqual(found.version, "0.2.0")

    def test_only_github_over_https_is_ever_contacted(self):
        """Catches: a tampered release page pointing the app at some other server."""
        for url in ("http://github.com/x", "https://evil.example.com/x", "https://github.com.evil.example/x",
                    "https://evilgithub.com/x"):
            with self.subTest(url=url), mock.patch.object(web.urllib.request.OpenerDirector, "open") as sent, \
                    self.assertRaises(UpdateError):
                ru._open(url)
            sent.assert_not_called()                    # (nothing is sent to a wrong place)

    def test_no_network_is_a_plain_message(self):
        """Catches: a crash with a traceback when the computer is offline."""
        with mock.patch.object(web.urllib.request.OpenerDirector, "open", side_effect=OSError("offline")):
            with self.assertRaisesRegex(UpdateError, "internet connection"):
                ru.get_json(ru.API_LATEST)


AT = "@"   # written apart, or the publish check takes these for email addresses
LOOKALIKES = (
    "http://github.com/x", "ftp://github.com/x", "//github.com/x", "", "file:///etc/hosts",
    "https://evilgithub.com/x", "https://github.com.evil.example/x", "https://sub.github.com/x",
    "https://evil.example/github.com", "https://github.com" + AT + "evil.example/x", "https://me" + AT + "github.com/x",
    "https://me:pw" + AT + "github.com/x", "https://github.com\\" + AT + "evil.example/x", "https://github.com:8443/x",
    "https://github.com:bad/x", "https://github.com./x", "https://github.com /x", "https://github.com/\r\nx",
    "https://g\u0456thub.com/x", "https://evilgithubusercontent.com/x", "https://githubusercontent.com.evil.example/x")


class Addresses(unittest.TestCase):
    def test_only_githubs_exact_hosts_over_https(self):
        """Catches: a look-alike host (evilgithub.com), a hidden user name in the address or another port being contacted,
        directly or through a redirect."""
        for url in LOOKALIKES:
            for redirected in (False, True):
                with self.subTest(url=url, redirected=redirected), self.assertRaises(web.UnsafeAddress):
                    web.check_address(url, redirected)
        for url in ("https://github.com/a/b", "https://api.github.com/repos/a/b", "https://GitHub.com:443/a"):
            web.check_address(url)

    def test_githubs_file_servers_count_only_after_a_redirect(self):
        """Catches: updates breaking because GitHub's own download servers are refused, or such a server (which holds
        anyone's files) being asked directly."""
        url = "https://objects.githubusercontent.com/some/file?sig=1"
        web.check_address(url, redirected=True)
        with self.assertRaises(web.UnsafeAddress):
            web.check_address(url)

    def test_a_redirect_is_checked_before_it_is_followed(self):
        """Catches: the first address being checked and the next one followed blindly."""
        handler, request = web.CheckedRedirects(), urllib.request.Request("https://github.com/a")
        with self.assertRaises(web.UnsafeAddress):
            handler.redirect_request(request, None, 302, "Found", {}, "https://evil.example/a")
        with self.assertRaises(web.UnsafeAddress):
            handler.redirect_request(request, None, 302, "Found", {}, "https://github.com" + AT + "evil.example/a")
        good = "https://release-assets.githubusercontent.com/a"
        self.assertEqual(handler.redirect_request(request, None, 302, "Found", {}, good).full_url, good)

    def test_the_real_opener_checks_redirects(self):
        """Catches: the checking handler written but never put into the opener that the updater uses."""
        built = []
        real = web.urllib.request.build_opener
        with mock.patch.object(web.urllib.request, "build_opener", lambda *h: built.append(h) or real(*h)), \
                mock.patch.object(web.urllib.request.OpenerDirector, "open", return_value="reply"):
            self.assertEqual(web.open_url("https://github.com/a", {}, 5), "reply")
        self.assertIn(web.CheckedRedirects, built[0])


class Downloading(TempFolderCase):
    DATA = b"pretend program" * 1000

    def release(self, data=None):
        return ru.release_from_api(fake_release(data=self.DATA if data is None else data),
                                   ru.WINDOWS_ASSET)

    def run_download(self, served: bytes, published_sha: str):
        reply = lambda url: io.BytesIO(served)          # noqa: E731
        return ru.download(self.release(), self.tmp / "dl", get=lambda url: published_sha + "  file\n",
                           opener=reply)

    def test_a_good_download_is_kept(self):
        """Catches: a correct file being rejected."""
        path = self.run_download(self.DATA, hashlib.sha256(self.DATA).hexdigest())
        self.assertEqual(path.read_bytes(), self.DATA)

    def test_a_changed_or_cut_short_download_is_thrown_away(self):
        """Catches: a corrupted or tampered file (same size, different content, or shorter or
        longer) being installed."""
        good = hashlib.sha256(self.DATA).hexdigest()
        for served in (b"X" * len(self.DATA), self.DATA[:-5], self.DATA + b"extra"):
            with self.subTest(size=len(served)), self.assertRaisesRegex(UpdateError, "checksum"):
                self.run_download(served, good)
            self.assertFalse((self.tmp / "dl" / ru.WINDOWS_ASSET).exists())

    def test_an_unreadable_checksum_refuses_the_update(self):
        """Catches: installing with no usable published checksum."""
        with self.assertRaisesRegex(UpdateError, "unreadable"):
            self.run_download(self.DATA, "not-a-hash")


class OncePerDay(TempFolderCase):
    def test_the_automatic_check_runs_at_most_once_a_day(self):
        """Catches: a check at every start-up (rate limit use), or never checking again."""
        stamp = self.tmp / "stamp.json"
        self.assertTrue(ru.check_is_due(1000, stamp))
        ru.record_check(1000, stamp)
        self.assertFalse(ru.check_is_due(1000 + ru.CHECK_EVERY_S - 1, stamp))
        self.assertTrue(ru.check_is_due(1000 + ru.CHECK_EVERY_S, stamp))
        stamp.write_text("garbage", encoding="utf-8")
        self.assertTrue(ru.check_is_due(5000, stamp))

    def test_checking_records_the_time_only_when_github_answered(self):
        """Catches: an offline start-up using up the day's check."""
        with mock.patch.object(ru, "record_check") as record, \
                mock.patch.object(ru, "asset_name", return_value=ru.MAC_ASSET):
            with self.assertRaises(UpdateError):
                ru.check(fetch=mock.Mock(side_effect=UpdateError("offline")))
            record.assert_not_called()
            self.assertEqual(ru.check(fetch=lambda url: None), [])
            record.assert_called_once_with()


class NamesAgree(unittest.TestCase):
    def test_file_names_match_in_the_app_the_build_scripts_and_the_workflow(self):
        """Catches: renaming a release file in one place so the app can't find what the build
        made, or the workflow publishes (an update that never arrives)."""
        read = lambda name: (PROJECT_ROOT / name).read_text(encoding="utf-8")   # noqa: E731
        self.assertIn(ru.MAC_ASSET, read("build_mac.sh"))
        self.assertIn(ru.WINDOWS_ASSET, read("build_exe.ps1"))
        workflow = read(".github/workflows/release.yml")
        for name in (ru.MAC_ASSET, ru.WINDOWS_ASSET, ru.LEGACY_MAC_ASSET, ru.LEGACY_WINDOWS_ASSET):
            self.assertIn(name, workflow)
        self.assertIn(ru.LEGACY_MAC_ASSET, read("build_mac.sh"))
        self.assertIn(ru.LEGACY_WINDOWS_ASSET, read("build_exe.ps1"))
        self.assertIn(ru.REPO, read("README.md"))
        self.assertIsNotNone(re.fullmatch(r"[\w.-]+/[\w.-]+", ru.REPO))

    def test_the_old_file_names_stay_exactly_what_frozen_0_2_2_and_0_3_0_look_for(self):
        """Catches: the old names being "tidied" away. Installed copies of 0.2.2 and 0.3.0 can't be
        changed and look for exactly these two names (and "<name>.sha256"); without them they
        find "no file for this computer" and never update."""
        self.assertEqual((ru.LEGACY_MAC_ASSET, ru.LEGACY_WINDOWS_ASSET),
                         ("StudentOrganizer-mac-arm64.zip", "StudentOrganizer-windows-x64.exe"))

    def test_only_one_job_creates_the_draft_release(self):
        """Catches: each build job running `gh release create --draft` (a draft doesn't lock its
        tag, so both succeed and every release got two drafts)."""
        workflow = (PROJECT_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("gh release create"), 1)
        self.assertLess(workflow.index("gh release create"), workflow.index("  build:"))
        self.assertIn("needs: draft", workflow)
        self.assertIn("--clobber", workflow)

    @unittest.skipIf(os.name == "nt", "the release workflow runs its bash lines on Linux only")
    @unittest.skipUnless(shutil.which("bash") and shutil.which("git"), "needs bash and git")
    def test_a_release_skips_testing_only_for_files_dev_tests_passed_apart_from_the_version_line(self):
        """Catches: the skip never matching (the release writes its own version into
        student_organizer/__init__.py, so a plain tree hash always differed), or matching when any
        other file differs. Runs the workflow's own comparison on made-up commits."""
        workflow = (PROJECT_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        function = re.search(r"^ +(norm\(\) \{.*?^ +\})$", workflow, re.M | re.S).group(1)
        self.assertIn("fetch-depth: 0", workflow)   # the comparison reads the test branch's commits
        with tempfile.TemporaryDirectory() as folder:
            def git(*args, **options):
                return subprocess.run(["git", "--git-dir", folder, "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                      check=True, capture_output=True, text=True, **options).stdout.strip()

            def commit(version, other, changelog="x"):   # a bare repository: the commit is built from blobs and trees
                def blob(text):
                    return git("hash-object", "-w", "--stdin", input=text)
                init = blob('__version__ = "%s"\n' % version)
                package = git("mktree", input=f"100644 blob {init}\t__init__.py\n")
                top = git("mktree", input=f"100644 blob {blob(changelog)}\tCHANGELOG.md\n100644 blob {blob(other)}\tother.py\n040000 tree {package}\tstudent_organizer\n")
                return git("commit-tree", top, "-m", "c")
            git("init", "-q", "--bare", "--template=")
            tested, released, changed = commit("0.3.0", "a"), commit("0.3.1", "a", "new notes"), commit("0.3.1", "b")

            def norm(commit_id):
                return subprocess.run(["bash", "-c", function + f"\nnorm {commit_id}"], env={**os.environ, "GIT_DIR": folder},
                                      check=True, capture_output=True, text=True).stdout
            self.assertEqual(norm(tested), norm(released))
            self.assertNotEqual(norm(released), norm(changed))

    @unittest.skipIf(os.name == "nt", "runs the workflow's own bash lines")
    def test_a_release_is_published_only_when_complete_and_only_once(self):
        """Catches: a release made public with a file missing, or before both systems are green; or a
        re-run replacing the files of a release people already download. Runs the workflow's own
        lines with a stand-in for GitHub's `gh`."""
        workflow = (PROJECT_ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        build, publish = workflow.split("\n  publish:\n")
        self.assertIn("needs: [draft, build]", publish)
        self.assertNotIn("\n    if:", publish)
        steps = {"publish": publish.split("run: |\n")[1], "upload": build.split("run: |\n")[-1]}
        files = [n + end for n in (ru.MAC_ASSET, ru.WINDOWS_ASSET, ru.LEGACY_MAC_ASSET, ru.LEGACY_WINDOWS_ASSET)
                 for end in ("", ".sha256")]
        gh = ('gh() { case "$*" in *isDraft*) echo "$DRAFT";; *"--json assets"*) echo "$NAMES";; '
              '*) echo "DID $*";; esac; }\ncat() { :; }\n')

        def run(step, draft, names):
            done = subprocess.run(["bash", "-eo", "pipefail", "-c", gh + textwrap.dedent(steps[step])],
                                  env={**os.environ, "TAG": "v9.9.9", "RUNNER_OS": "macOS", "DRAFT": draft,
                                       "NAMES": "\n".join(names)}, capture_output=True, text=True)
            return done.returncode, [x for x in done.stdout.splitlines() if x.startswith("DID")]
        self.assertEqual(run("publish", "true", files), (0, ["DID release edit v9.9.9 --draft=false --latest"]))
        for lost in files:
            with self.subTest(missing=lost):
                self.assertEqual(run("publish", "true", [f for f in files if f != lost]), (1, []))
        self.assertEqual(len(run("upload", "true", [])[1]), 2)
        for step in steps:
            self.assertEqual(run(step, "false", files), (0, []))


if __name__ == "__main__":
    unittest.main()
