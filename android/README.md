# BUIDL Android

Interface nativa Java com núcleo Python incluído via Chaquopy. A análise, as prévias e os downloads acontecem no aparelho. A captura de cookies abre um navegador interno para o login do próprio usuário. Dados de usuários não são incluídos no APK.

Requisitos: JDK 21, Python 3.14, Android SDK plataforma 36 e build-tools 36.0.0. O aplicativo suporta Android 7+ em arm64-v8a e x86_64.

## Windows

Na raiz do repositório, depois de criar `.venv` e instalar as dependências conforme o README principal:

```powershell
$env:JAVA_HOME = 'C:\caminho\para\jdk-21'
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:CHAQUOPY_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
powershell -NoProfile -ExecutionPolicy Bypass -File android\build.ps1
```

O script verifica o SHA-256 da distribuição Gradle antes de extraí-la. Também é possível usar `android/gradlew.bat -p android :app:assembleDebug`.

## Linux

Com JDK, Python e SDK instalados:

```bash
export JAVA_HOME=/caminho/para/jdk-21
export ANDROID_HOME=/caminho/para/android-sdk
export CHAQUOPY_PYTHON="$(command -v python3.14)"
sdkmanager 'platforms;android-36' 'build-tools;36.0.0'
cd android
chmod +x gradlew
./gradlew :app:assembleDebug --no-daemon
```

Saída: `android/app/build/outputs/apk/debug/app-debug.apk`, considerando a raiz do repositório. O wrapper Gradle e seu checksum estão versionados; SDK, caches e ferramentas baixadas ficam fora do Git.

## Testes nativos

Na pasta `android`:

```bash
./gradlew :app:assembleQa :app:assembleQaAndroidTest -Pqa
```

O pacote QA usa `com.sujirobase.buidl.qa`, separado do aplicativo principal. Na raiz do repositório, `bash android/run-recovery-qa.sh` inicia o servidor local e valida a recuperação no emulador conectado. Os testes de entrega completa exigem um usuário Android temporário, conforme as verificações do próprio teste; não execute esses testes sobre dados pessoais.

O APK é debug assinado para instalação manual. Chaves `.jks`/`.keystore`, cookies, históricos, filas e configurações locais não são versionados. A chave de uma compilação independente pode diferir da usada no APK publicado.
