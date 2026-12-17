"""Build a standalone APK with JDK 21 and Android SDK 35."""
import os
from pathlib import Path
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .build import build, out, src


def package():
    build()
    sdk = Path(os.environ["ANDROID_HOME"])
    tools = sdk / "build-tools/35.0.0"
    platform = sdk / "platforms/android-35/android.jar"
    java = Path(os.environ["JAVA_HOME"]) / "bin"
    android = src / "android"
    apk = out.parent / "MolarCalculator.apk"
    keys = src.parent / ".molar-signing"
    keys.mkdir(exist_ok=True)
    store = keys / "mobile.p12"
    password = keys / "password.txt"
    with TemporaryDirectory(dir=out.parent) as folder:
        work = Path(folder)

        def run(*args):
            subprocess.run(args, cwd=work, check=True)

        (work / "res/drawable-nodpi").mkdir(parents=True)
        (work / "assets").mkdir()
        shutil.copy(src / "192.png", work / "res/drawable-nodpi/icon.png")
        shutil.copy(out.parent / "molar-mobile.html", work / "assets/index.html")
        run(tools / "aapt.exe", "package", "-M", android / "AndroidManifest.xml",
            "-S", "res", "-A", "assets", "-I", platform, "-F", "base.apk")
        run(java / "javac.exe", "--release", "8", "-classpath", platform,
            "-d", "classes", android / "MainActivity.java")
        run(java / "java.exe", "-cp", tools / "lib/d8.jar", "com.android.tools.r8.D8",
            "--min-api", "26", "--lib", platform, *work.glob("classes/**/*.class"))
        with ZipFile(work / "base.apk", "a") as archive:
            archive.write(work / "classes.dex", "classes.dex")
        run(tools / "zipalign.exe", "4", "base.apk", "aligned.apk")
        if not store.exists():
            if not password.exists():
                password.write_text(secrets.token_hex(24), encoding="ascii")
            run(java / "keytool.exe", "-genkeypair", "-alias", "mobile", "-keystore", store,
                "-storepass:file", password, "-keyalg", "RSA", "-keysize", "3072",
                "-validity", "10000", "-dname", "CN=Auto-Origin Molar Calculator")
        signer = [java / "java.exe", "-jar", tools / "lib/apksigner.jar"]
        run(*signer, "sign", "--ks", store, "--ks-pass", "file:" + str(password),
            "--out", "signed.apk", "aligned.apk")
        run(*signer, "verify", "--verbose", "signed.apk")
        run(tools / "zipalign.exe", "-c", "4", "signed.apk")
        shutil.copy(work / "signed.apk", apk)


if __name__ == "__main__":
    package()
