# Moore Threads GPU(MUSA)

[English](../../../MUSA.md) · [简体中文](../../zh/docs/MUSA.md) · [日本語](../../ja/docs/MUSA.md) · 한국어

MUSA는 Moore Threads의 연산 플랫폼입니다. 이 문서는 Linux x86-64에서 ACE Music V1 Flash용 MUSA 환경을 준비합니다. PyTorch의 MUSA 빌드, vLLM의 MUSA 빌드, MATE 연산 라이브러리와 이 패키지를 설치합니다. 검증 환경은 MTT S5000(80 GB), MUSA SDK 5.2.0, CPython 3.12, PyTorch 2.13, vLLM 0.32입니다.

여기서는 uv를 사용하지 않으며 따라야 할 잠금 파일도 없습니다. MUSA wheel은 Moore Threads 자체 패키지 인덱스에서 배포되고 하나의 Python 버전에 고정되어 있으므로, 직접 만든 가상 환경에 pip로 설치합니다.

서비스가 이 환경을 대신 준비하지는 않습니다. `acemusic setup`은 고정된 NVIDIA CUDA 환경을 설치하므로 Moore Threads 카드에서는 중단하고 이 문서를 안내합니다. `acemusic hardware`도 카드를 표시하고 같은 설명을 출력합니다. 아래에서 환경을 준비한 뒤 그 인터프리터를 `ACEMUSIC_PYTHON`으로 지정하세요.

카드의 사용 방식은 두 가지로 결정됩니다.

- **정밀도.** 현재 이 플랫폼에서 지원이 가장 잘 되는 정밀도는 bfloat16이며, 이 문서도 그것으로 검증했습니다. FP8도 블록 단위 스케일링 경로로 실행되며 더 작습니다. MTT S5000에서는 INT4를 지원하지 않습니다. 디코드 속도가 FP8의 약 절반입니다.
- **백엔드.** 언어 모델은 vLLM의 MUSA 빌드에서, DiT와 오디오 디코더는 PyTorch에서 실행되며 같은 카드를 공유합니다. `drafter/`의 공개된 DSpark 드래프트 모델을 기본으로 사용합니다. GGUF 변환이나 C++ 프로그램이 필요하지 않습니다.

## 필요한 것

아래는 이 문서를 검증할 때 사용한 버전입니다. PyTorch 두 패키지, `torchvision`/`torchaudio`, MATE 두 패키지는 같은 릴리스 계열로 맞추세요.

| 구성 요소 | 여기서 사용한 버전 |
| --- | --- |
| GPU와 드라이버 | MTT S5000, 80 GB; `mthreads-gmi` 2.4.2, 드라이버 5.2.0 |
| 운영 체제 | Ubuntu 22.04, x86-64 |
| Python | CPython 3.12 |
| MUSA SDK | 5.2.0 |
| PyTorch | `torch`와 `torch_musa` 2.13.0.post1+musa5.2.0 |
| 비전과 오디오 | `torchvision` 0.28.0.post1, `torchaudio` 2.11.0.post2, 모두 `+musa5.2.0` |
| torchada | 0.1.117 |
| Triton | 3.6.0 |
| vLLM | 0.32.0, `vllm-musa` 0.32.0-dev 기반 |
| MATE | `mate`와 `mate-mubin` 0.2.8.post2 |
| DiT 게이트 델타 규칙 | `flash-linear-attention` 0.6.1 |
| DiT 합성곱(선택) | `causal_conv1d` 1.7.0 |

모델에 약 13 GB의 디스크가 필요하고 환경용 공간이 더 필요합니다.

## 1. MUSA SDK 5.2.0

Moore Threads의 [설치 안내](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide)에 따라 드라이버, 툴킷, muDNN을 설치합니다. APT 소스를 설정한 뒤 패키지는 다음과 같습니다.

```sh
sudo apt install mthreads-driver musa-toolkit mudnn
sudo usermod -aG render,video "$USER"
sudo reboot
```

재부팅한 뒤 드라이버와 툴킷이 응답하는지, `MUSA_HOME`과 라이브러리 경로가 설정되었는지 확인합니다.

```sh
mthreads-gmi
musa_version_query
echo "$MUSA_HOME" "$LD_LIBRARY_PATH"
```

`mthreads-gmi`는 카드 이름, 드라이버 버전, 카드의 전체 메모리를 출력합니다. `acemusic hardware`는 드라이버가 `/sys/class/drm`에 공개하는 항목으로 카드를 찾고, 벤치마크는 메모리 샘플과 드라이버 버전을 `mthreads-gmi`에서 읽습니다.

여러 카드 중 일부만 사용하려면 서비스를 시작하기 전에 `MUSA_VISIBLE_DEVICES`를 설정하세요([설치 안내](https://docs.mthreads.com/musa-sdk/version-5.2.0/install_guide#5-%E9%85%8D%E7%BD%AE%E5%85%B6%E4%BB%96%E9%80%89%E9%A1%B9) 참고). 모델 프로세스는 서비스의 셸에서 이 변수를 상속합니다.

## 2. CPython 3.12 환경

MUSA PyTorch wheel은 CPython 3.12용으로만 배포됩니다. 3.12로 환경을 만들고 활성화하여 아래 모든 명령과 이후 서비스가 같은 인터프리터를 사용하도록 하세요.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

활성화가 중요한 이유는 `pip`만이 아닙니다. torchada는 첫 임포트 때 작은 확장을 빌드하므로 `PATH`에 `ninja`와 컴파일러가 필요하고, 활성화된 환경에는 이들이 있습니다.

## 3. PyTorch, Triton, torchada

MUSA wheel을 Moore Threads 인덱스에서 설치합니다. 이 단계에서는 그 인덱스만 사용하고 의존성 없이 설치하세요. 같은 패키지 이름이 공개 PyPI에는 무관한 CUDA 프로젝트로 존재하며, 버전을 고정하지 않은 `torch`는 그쪽으로 해석됩니다.

```sh
export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" \
  torch==2.13.0.post1+musa5.2.0 torch_musa==2.13.0.post1+musa5.2.0 \
  torchvision==0.28.0.post1+musa5.2.0 torchaudio==2.11.0.post2+musa5.2.0

python -m pip uninstall -y triton
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" triton==3.6.0
```

MUSA Triton은 `triton`이라는 이름으로 배포되므로 CUDA Triton을 먼저 제거해야 합니다. `vllm-musa`의 `requirements/musa_private.txt`에는 해당 릴리스를 빌드할 때 사용한 Triton이 고정되어 있으니, 다른 버전이 적혀 있으면 그 파일을 따르세요. `torchada`는 일반 공개 패키지이며, 이 코드베이스의 CUDA 호출을 MUSA 장치로 전달하는 역할을 합니다.

```sh
python -m pip install --index-url https://pypi.org/simple \
  torchada==0.1.117 ninja "setuptools>=80.10.2,<81"
```

## 4. MUSA용 vLLM

[vllm-musa](https://github.com/MooreThreads/vllm-musa)의 해당 브랜치를 복제하고, 먼저 MUSA 의존성, 다음으로 일반 빌드 의존성, 마지막으로 엔진 자체를 설치합니다. 순서가 중요합니다. `setup.py`는 빌드 중에 MUSA 스택을 해석합니다.

```sh
git clone --branch v0.32.0-dev --single-branch https://github.com/MooreThreads/vllm-musa.git
cd vllm-musa

export MUSA_PIP_INDEX_URL=https://dl.mthreads.com/repo/api/pypi/pypi/simple
export PYPI_INDEX_URL=https://pypi.org/simple

python -m pip install --no-deps --index-url "${MUSA_PIP_INDEX_URL}" -r requirements/musa_private.txt
python -m pip install --index-url "${PYPI_INDEX_URL}" -r requirements/build.txt -r requirements/common.txt
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" --extra-index-url "${PYPI_INDEX_URL}" -r requirements/musa_private.txt
python -m pip install . --no-build-isolation -v
```

빌드는 고정된 업스트림 커밋을 GitHub에서 가져오며 기본적으로 `https://gh-proxy.org/`를 거칩니다. `VLLM_MUSA_GIT_PROXY=0`을 설정하면 GitHub에서 직접 가져옵니다. 어떤 릴리스가 어떤 MUSA wheel을 요구하는지는 `requirements/musa_private.txt`가 기준입니다.

## 5. MATE

DiT와 언어 모델은 일부 어텐션과 GEMM 연산을 [MATE](https://mate-docs.mthreads.com/latest/install.html)에 맡기며, MATE는 `mate-mubin`을 통해 미리 빌드된 커널을 제공합니다. 두 패키지를 MUSA 인덱스에서 설치합니다.

```sh
python -m pip install --index-url "${MUSA_PIP_INDEX_URL}" mate mate-mubin
mate check
```

`mate download-mubin`은 오프라인 호스트를 위해 커널 전체를 내려받습니다. `mate install-mubin-wheel`은 실행 중인 MATE 버전에 맞는 wheel을 설치합니다. 둘 다 없으면 MATE는 처음 사용할 때 필요한 커널 객체를 내려받습니다.

## 6. 이 패키지

이 프로젝트의 소스 디렉터리를 의존성 없이 설치한 뒤 순수 Python 의존성을 추가합니다. `--no-deps`는 pip가 MUSA 스택을 교체하지 않게 합니다. 이 패키지는 `numpy>=2.3`, `scipy>=1.18`, `py3langid>=0.3`을 선언하지만, MUSA 환경은 wheel이 대상으로 하는 더 오래된 수치 라이브러리를 유지합니다.

```sh
python -m pip install --no-deps --no-build-isolation -e .

python -m pip install --index-url https://pypi.org/simple \
  pyyaml soundfile tinytag loguru "transformers>=5.20" "safetensors>=0.8" "py3langid>=0.3,<0.4"

python -m pip install --index-url https://pypi.org/simple \
  "flash-linear-attention>=0.6,<0.7" "compressed-tensors>=0.17"
```

`flash-linear-attention`은 DiT 게이트 델타 규칙의 Triton 커널을 제공합니다. `compressed-tensors`는 양자화된 언어 모델을 로드하는 데 필요하며 vLLM도 설치합니다.

`causal_conv1d`는 선택 사항이며 DiT의 합성곱과 언어 모델의 짧은 합성곱을 빠르게 합니다. 없으면 둘 다 느린 PyTorch 경로를 사용합니다. MUSA 빌드는 별도 저장소에서 배포됩니다: [xushengyuan/causal-conv1d-musa](https://github.com/xushengyuan/causal-conv1d-musa).

`pytorch` 추가 항목의 다른 것은 필요하지 않습니다. PyTorch는 이미 설치되어 있고, `vllm` 추가 항목은 MUSA 빌드 위에 CUDA 빌드를 설치하므로 사용할 수 없습니다.

## 7. 환경 확인

활성화된 환경에서 다음 네 가지를 확인합니다. 첫 번째는 MUSA 런타임을, 두 번째는 `torch.cuda`가 이제 MUSA 장치를 가리킨다는 것을, 세 번째는 이 패키지가 설치하는 호환 계층을, 네 번째는 vLLM 플랫폼을 보여 줍니다.

```sh
python -c "import torch, torch_musa; print(torch.__version__, torch_musa.__version__, torch.musa.is_available())"

python -c "from acemusic.host.accelerator import enable_gpu_compatibility; print(enable_gpu_compatibility()); import torch; print(torch.cuda.get_device_name(0), torch.device('cuda').type)"

python -c "from vllm.platforms import current_platform; print(current_platform.is_musa(), current_platform.get_device_capability())"

python -c "from vllm_musa import musa_platform_plugin; print('MUSA plugin loaded')"
```

`enable_gpu_compatibility()`가 `True`를 반환하고 `torch.device('cuda').type`이 `musa`를 출력하는 것이 기대 결과입니다. 코드베이스는 `"cuda"`와 비교하지 않고 `is_gpu_type()`으로 판단하므로 두 표기가 같은 경로를 지납니다.

## 8. 빌드와 실행

다른 머신과 마찬가지로 Rust로 프로그램을 빌드하고, 2단계의 인터프리터로 서비스를 시작합니다. 이 카드에서는 서비스가 vLLM과 PyTorch를 스스로 선택하고, `drafter/`에 공개된 DSpark 드래프트 모델이 있으면 사용합니다. 속도 측정에 사용한 구성입니다. 이 카드에서는 KV 캐시와 메모리 비율을 선택하지 않으므로 직접 전달하세요.

```sh
cargo build --release --locked

export ACEMUSIC_PYTHON="$PWD/.venv/bin/python"
export MUSA_VISIBLE_DEVICES=0

./target/release/acemusic service start --models /path/to/models --out /path/to/songs \
  --gpu-memory-utilization 0.5 --kv-cache-memory-bytes 4294967296
```

`--gpu-memory-utilization`과 `--kv-cache-memory-bytes`는 카드를 공유하는 DiT와 디코더를 고려해 vLLM의 규모를 정합니다. 위 값은 한 번에 한 곡을 생성하는 80 GB 카드에 적합합니다. DiT와 디코더는 NVIDIA GPU와 같은 CUDA 코드 경로를 사용하며 추가 설정이 필요 없습니다.

`--drafter DIR`로 다른 드래프트 모델을 지정할 수 있습니다. `ACEMUSIC_AUTO_CONFIG=0`은 드래프트 모델 사용 여부를 포함해 모든 선택을 직접 하게 합니다. 서비스 로그에 실제로 적용된 드래프트 모델이 표시됩니다.

`acemusic hardware`는 카드를 나열하고 이 문서의 단계를 안내합니다. `acemusic setup`은 의도적으로 거부하고 이 문서를 안내합니다.

Python에서 언어 모델만 실행하려면 `python -m acemusic.generate`가 vLLM을 임포트할 수 있을 때 이를 사용합니다. 드래프트 모델은 서비스만 기본으로 추가하므로 `--drafter /path/to/models/drafter`를 직접 전달하세요. `acemusic service start`와 `acemusic serve`에 `--backend pytorch --lm-backend vllm`이 필요한 것은 자동 설정을 끈 경우뿐입니다.

## 9. 정밀도

현재 이 플랫폼에서 지원이 가장 잘 되는 정밀도는 bfloat16입니다. `lm/`에 공개된 가중치가 있어 변환이 필요 없고, 이 문서도 그것으로 검증했습니다. 메모리 제약이 없다면 이것을 사용하세요.

FP8도 블록 단위 스케일링 경로로 실행되며 더 작고 빠릅니다. 다른 플랫폼과 같은 도구로 체크포인트를 변환합니다. `--fp8-block`은 float8 가중치를 128×128 타일마다 하나의 스케일로 쓰고, 토큰별 동적 활성 스케일을 사용합니다. MUSA GEMM 경로가 읽는 레이아웃이며, 한 타일 행보다 작은 투영은 bfloat16으로 남습니다.

```sh
python src/tools/quantize_lm.py --source /path/to/lm --out /path/to/models/lm-fp8 --fp8-block
```

그다음 `--precision fp8`로 서비스를 시작하거나 `--target /path/to/models/lm-fp8`을 지정합니다. 양자화된 체크포인트는 양자화된 채로 로드됩니다. 언어 모델 플러그인이 vLLM의 능력 판정을 이 카드가 보고하는 값까지 낮추므로, 압축된 체크포인트는 메모리에서 bfloat16으로 역양자화되지 않고 FP8 커널로 전달됩니다. 이 플랫폼에서 FP8 지원은 bfloat16 경로보다 새로우므로 더 빨라질 것이라 단정하지 말고 직접 곡으로 측정하세요.

MTT S5000에서는 INT4(`lm-int4`)를 지원하지 않습니다. Triton W4A16 커널로 로드되지만, 4비트 경로가 Triton에서 니블을 하나씩 풀고 BF16으로 곱하므로 디코드 속도가 FP8의 약 절반입니다.

## 10. 이 카드에서 코드가 하는 일

다음은 코드베이스가 MUSA를 따로 다루는 지점입니다. 나머지는 장치에 의존하지 않습니다.

- `acemusic/host/accelerator.py`는 순수 PyTorch 워커마다 첫 `import torch` 전에 `torch_musa`와 `torchada`를 임포트하고 `TORCHADA_FORCE_CUDA_AVAILABLE=1`을 설정하여 `torch.cuda.is_available()`이 CUDA에서와 같은 답을 하게 합니다. vLLM 워커는 이렇게 하지 않습니다. vLLM의 MUSA 빌드는 자체 플랫폼 플러그인으로 장치를 활성화합니다.
- `is_gpu_type()`이 `cuda`와 `musa`를 모두 받아들이므로 float16 오디오 디코더, 저메모리 모드, 컴파일, DiT 커널, 그래프 캡처가 모두 CUDA 동작을 유지합니다.
- DiT의 게이트 델타 규칙은 16토큰 청크로 제한됩니다. flash-linear-attention이 이 플랫폼에서 올바르게 계산하는 크기입니다.
- `ACEMUSIC_COMPILE=1`을 설정하지 않으면 오디오 디코더의 TorchInductor는 꺼진 상태입니다.
- vLLM 워커는 Moore Threads 빌드가 기대하는 환경 변수를 설정하며, 워커 프로세스의 spawn을 포함합니다. `VLLM_PLUGINS`는 건드리지 않으므로 이 프로젝트의 플러그인이 빠지지 않습니다.
- `daemon/launch.rs`는 이 카드에서 vLLM과 PyTorch를 명시적으로 시작하고 `MODELS/drafter`에 공개된 드래프트 모델이 있으면 `--drafter`를 추가하므로 기본 구성에 계획 행이 필요 없습니다. `acemusic hardware`는 이 카드에 측정된 계획이 없다고 보고합니다.
- `acemusic/profile`은 이 플랫폼을 인식하고 `mthreads-gmi`로 드라이버 정보를 읽으며 `MUSA_VISIBLE_DEVICES`를 이해합니다.

MTT S5000에서 세 정밀도의 실측 처리량과 메모리, 그리고 드래프트 모델을 사용한 4곡 속도 행은 [백엔드 README](../acemusic/backend/README.md)와 [결과](RESULTS.md#speed)에 있습니다.

## 11. 문제 해결

- **`Failed to load torchada C++ ops: Ninja is required`가 나옵니다.** 환경이 활성화되지 않아 `PATH`에 `ninja`가 없습니다. 활성화하거나 `python -m pip install ninja`를 실행하세요. 확장이 없어도 torchada는 장치를 리디렉션하므로 경고일 뿐 결함은 아닙니다.
- **`torch.device('cuda').type`이 `musa`를 출력합니다.** 정상입니다. torchada가 CUDA 표기를 MUSA 장치로 매핑하며, 코드가 `is_gpu_type()`을 쓰는 이유이기도 합니다.
- **`acemusic hardware`가 계획을 추천하지 않고 `acemusic setup`이 거부합니다.** 이 카드에서는 둘 다 의도된 동작입니다. 환경은 이 문서에서 준비하고, 서비스는 vLLM과 PyTorch를 시작하며 `drafter/`를 기본으로 사용합니다. 이 문서를 따르고 8단계의 메모리 플래그를 전달하세요.
- **서비스가 잘못된 장치에서 시작합니다.** 서비스를 시작하는 셸에서 `MUSA_VISIBLE_DEVICES`를 내보내세요. 모델 프로세스가 이를 상속합니다.
- **vLLM이 이 프로젝트의 플러그인을 찾지 못합니다.** `VLLM_PLUGINS`는 설정하지 않은 채로 두어야 합니다. 이 프로젝트는 자체 플러그인을 허용 목록에 추가하며, 직접 설정한 값은 그것 또는 플랫폼 플러그인을 제외할 수 있습니다.
- **첫 곡이 느립니다.** 첫 실행에서 이 카드용 Triton과 MATE 커널을 컴파일하며, 이후에는 캐시를 읽습니다.
