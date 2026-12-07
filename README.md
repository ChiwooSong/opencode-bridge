# OpenCode Bridge for Claude Code

Windows의 Claude Code가 WSL에서 실행되는 OpenCode에 개발 작업을 맡기고 같은 세션에서 결과를 검토하는 스킬입니다. Claude는 변경 범위와 합격 조건을 정하고, 계획을 승인한 뒤 실제 diff와 테스트를 확인합니다.

## 연결 진단과 설치

Windows에 Node.js 20 이상, Python 3.8 이상, Claude Code CLI, WSL이 필요합니다. 대상 WSL 사용자 환경에는 Python 3.8 이상과 OpenCode가 필요합니다. Windows PowerShell에서 대상 프로젝트 폴더로 이동한 뒤 실행합니다.

```powershell
npx --yes @woody_s/opencode-bridge@latest install
```

`setup`은 사용자와 프로젝트 경로, OpenCode 버전, 세션·상태 API를 확인합니다. 배포판 또는 바이너리를 직접 지정하려면 예를 들어 `setup --distro Ubuntu --bin /usr/local/bin/opencode`를 사용합니다. 출력이 `connected`이면 브리지 연결이 확인된 상태입니다. 모델 사용 가능 여부는 첫 작업 응답으로 확인합니다.

`install`은 현재 사용자의 Claude Code 설정 경로 아래 `skills/opencode-bridge`에 스킬을 등록합니다. 기본 설정 경로는 `~/.claude`이며 `CLAUDE_CONFIG_DIR`을 지원합니다. 같은 명령으로 공식 0.1.0 설치본을 업그레이드할 수 있습니다. 직접 수정한 파일이 있으면 해당 경로를 표시하고 중단합니다.

## Claude Code에서 사용하기

```powershell
npx --yes @woody_s/opencode-bridge@latest setup --cli-only --server http://127.0.0.1:4096
```

관리 API 접근이 제한되고 기존 세션으로 `opencode run --server URL -s ID`가 가능한 환경에서는 설치한 스킬에 “CLI 전용 모드로 이 서버와 세션을 사용해 줘”라고 요청하세요. 연결 진단은 `setup --cli-only --server http://127.0.0.1:4096`처럼 실행합니다. 포트는 실제 TUI의 값으로 바꿉니다. 세션 상태는 TUI에서 확인하고, 브리지는 CLI의 JSON 응답으로 계획과 구현 결과를 연결합니다.

```text
/opencode-bridge 현재 프로젝트에서 이어갈 수 있는 OpenCode 세션을 조회해 줘.
```

```text
/opencode-bridge OpenCode에게 이 오류의 원인과 수정 계획을 조사시켜 줘.
계획을 네가 검토하고, 승인한 범위만 구현시킨 뒤 회귀 테스트를 직접 실행해 줘.
```

2.x에서는 같은 WSL 사용자의 공유 서비스, 1.x에서는 대상 세션을 소유한 TUI 또는 서버의 루프백 주소를 사용합니다. 구현 요청에는 해당 세션에서 마지막으로 받은 계획 메시지 ID가 필요합니다. 중복 제출이나 전달 여부가 불확실한 요청은 차단하며, Claude가 이력과 파일 상태를 확인한 뒤 후속 작업을 결정합니다. 파일 접근 권한은 OpenCode의 실행 환경과 권한 설정을 따릅니다. [감독·복구 절차](opencode-bridge/SKILL.md)

## 0.1.0 검증 범위

- Windows에서 WSL OpenCode 2.4.5의 실제 모델로 세션 문맥 유지, 계획 ID 확인, 승인 후 파일 생성을 검증했습니다. 생성 파일의 바이트를 독립적으로 대조했습니다.
- WSL OpenCode 1.1.20에서는 세션 생성·상태 조회·전달 확인을 검증했습니다. 외부 모델의 사용 한도로 전체 응답 검증은 보류했습니다.
- Claude Code 2.1.333에서 설치된 스킬을 발견했습니다. 테스트 환경의 Claude API 인증 오류로 Claude 모델이 전체 감독 과정을 수행하는 종단 간 검증은 보류했습니다.

설치기 테스트는 `npm test`, 세션 감독 테스트는 Linux 또는 WSL에서 `python3 tests/opencode-bridge/test_worker.py`로 실행합니다. [MIT 라이선스](LICENSE)
