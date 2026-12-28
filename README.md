# gigavader — simpdl_v1

Aplicativo BUIDL para organizar e baixar mídias de tópicos XenForo, com interface Dark Purple para Windows e Android.

[Baixar EXE e APK da release simpdl_v1](https://github.com/sujirobase-ctrl/gigavader/releases/tag/simpdl_v1).

Inclui análise progressiva, acompanhamento de páginas e tempo estimado, seleção de arquivos, prévias, pausa e retomada, histórico com limpeza e conferência das tentativas por página e publicação. O resumo e os detalhes da conferência podem ser selecionados; **Copiar página completa** inclui os detalhes além das linhas visíveis.

Os pacotes são gerados somente a partir do código: não incluem cookies, contas, histórico, configurações pessoais, filas salvas ou downloads. Cada usuário escolhe os próprios links, pasta e sessão. Use apenas conteúdo ao qual você tenha acesso e autorização para baixar. A conferência registra as tentativas do conteúdo identificado; páginas inacessíveis ou conteúdo não reconhecido precisam de revisão.

## Compilar o EXE no Windows

Requer Windows 10/11, Python 3.14 de 64 bits e Microsoft Edge WebView2 Runtime. Execute na raiz de uma cópia do repositório:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-windows-tested.txt
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm buidl-desktop.spec
```

Saída: `dist/BUIDL-2.0.0-Dark-Purple.exe`. O nome da release não altera a versão interna 2.0.0. No primeiro uso, os dados são criados na área do próprio usuário do Windows, em `%LOCALAPPDATA%/BUIDL`.

Para executar a partir do código:

```powershell
.\.venv\Scripts\python.exe desktop.py
```

## Compilar o APK

O Android usa interface nativa Java e o mesmo núcleo Python via Chaquopy. Requer JDK 21, Python 3.14 e Android SDK com plataforma 36/build-tools 36.0.0. Suporta Android 7+ em arm64-v8a e x86_64.

```powershell
$env:JAVA_HOME = 'C:\caminho\para\jdk-21'
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
$env:CHAQUOPY_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
powershell -NoProfile -ExecutionPolicy Bypass -File android\build.ps1
```

Saída: `android/app/build/outputs/apk/debug/app-debug.apk`. Veja [android/README.md](android/README.md) para Linux e testes Android.

O APK é debug assinado para instalação manual. A chave privada não faz parte do repositório. Uma compilação assinada com outra chave não substitui uma instalação anterior sem reinstalação; mantenha sua própria chave se precisar distribuir atualizações compatíveis.

## Testes e GitHub Actions

```powershell
.\.venv\Scripts\python.exe -m pytest tests --ignore=tests/test_e2e.py --ignore=tests/test_mobile_bridge.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_mobile_bridge.py -q
.\.venv\Scripts\python.exe -m tests.test_e2e
```

Os testes automáticos usam conteúdo sintético e servidores locais. O workflow [Build and test BUIDL](.github/workflows/build.yml) testa o núcleo, compila o EXE no Windows e o APK no Linux, valida o executável e testa a recuperação de downloads em um emulador Android. Pode ser iniciado por push, pull request ou **Actions → Run workflow**. Os artefatos ficam na execução do Actions.

Não adicione cookies, exportações de navegador, chaves de assinatura, `.env`, históricos, relatórios pessoais ou arquivos baixados ao Git. As pastas de build e os dados locais estão excluídos pelo `.gitignore`.

## Origem e licença

Esta versão parte do [Simpsus](https://github.com/sujirobase-ctrl/Simpsus). Os resolvers e a detecção de hosts usam o [ForumPostDownloader](https://github.com/SkyCloudDev/ForumPostDownloader) como referência. O limitador de velocidade deriva do [BunkrDownloader de Lysagxra](https://github.com/Lysagxra/BunkrDownloader). A distribuição combinada inclui a [GNU GPL v3](LICENSE). O código próprio das versões anteriores tinha a licença MIT indicada nos metadados originais.
