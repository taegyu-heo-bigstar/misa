# MISA-SD — UML Sequence Diagram

Version: 0.0.1 | Status: Design draft
Misa = 추론 제공자, ShinigamiEye = 모델 정의. 요구사항 참조는 재구성된 [SRS](../requirements/SRS.md)의 잠정 ID를 사용한다.

## SD-001 전체 실행 (P0)

```mermaid
sequenceDiagram
    actor Operator
    participant App as MisaApplication
    participant Input as InputAdapter
    participant MTX as MediaMTX
    participant FM as FrameManager
    participant PE as PipelineEngine
    participant M as Misa
    participant Eye as ShinigamiEye
    participant RM as ResultManager
    participant Out as OutputRouter
    participant Client as Consumer
    Operator->>App: Start(config)
    App->>PE: Validate pipeline
    App->>M: Initialize
    M->>Eye: Resolve model
    App->>Input: Open stream
    Input->>MTX: Subscribe RTSP
    MTX-->>Input: Connected
    App-->>Operator: RUNNING
    loop Video processing
        MTX-->>Input: Video packets
        Input->>Input: Decode
        Input->>FM: Push frame
        FM-->>PE: Frame
        PE->>M: Inference request
        M->>M: Execute with selected eye
        M-->>PE: Normalized result
        PE->>PE: Tracking and postprocessing
        PE->>RM: Merge results
        PE->>Out: ProcessingResult and FrameRef
        par Video output
            Out->>MTX: Publish processed stream
            MTX-->>Client: Video
        and Image output if enabled
            Out-->>Client: Image
        and Metadata output if enabled
            Out-->>Client: JSON
        end
    end
    Operator->>App: Stop
    App->>PE: Shutdown
    App->>M: Release resources
    App->>Input: Close stream
    App->>Out: Shutdown
    App-->>Operator: IDLE
```

## SD-002 초기화 (P0)
FR-CTL, FR-PLN, FR-INF, FR-LOC, FR-INP.

```mermaid
sequenceDiagram
    actor Operator
    participant App as MisaApplication
    participant Config as PipelineConfig
    participant Engine as PipelineEngine
    participant Registry as ModuleRegistry
    participant M as Misa
    participant Eye as ShinigamiEye
    participant Input as InputAdapter
    participant Output as OutputRouter
    Operator->>App: Start(config_path)
    App->>App: INITIALIZING
    App->>Config: Load configuration
    Config-->>App: PipelineConfig
    App->>Engine: Validate configuration
    Engine->>Registry: Check available modules
    Registry-->>Engine: Module definitions
    Engine->>Engine: Validate dependencies
    alt Invalid configuration
        Engine-->>App: ValidationError
        App->>App: ERROR
        App-->>Operator: Initialization failed
    else Valid configuration
        App->>Engine: Initialize modules
        Engine->>M: Initialize provider
        M->>Eye: Resolve model specification
        alt LocalMisa
            M->>M: Load model into CPU/GPU
        else RemoteMisa
            M->>M: Configure API client
        end
        M-->>Engine: Ready
        App->>Output: Initialize outputs
        App->>Input: Connect video source
        alt Resources ready
            Input-->>App: Connected
            App->>App: RUNNING
            App-->>Operator: Started
        else Initialization failed
            App->>App: Release acquired resources
            App->>App: ERROR
            App-->>Operator: Failed
        end
    end
```

## SD-003 로컬 추론 (P0)
FR-LOC, FR-INF, FR-PRC-DET, FR-PRC-TRK.

```mermaid
sequenceDiagram
    participant PE as PipelineEngine
    participant DM as DetectionModule
    participant M as LocalMisa
    participant Eye as ShinigamiEye
    participant RT as InferenceRuntime
    participant TM as TrackingModule
    participant RM as ResultManager
    PE->>DM: Process(frame)
    DM->>M: Detect(frame, eye_id)
    M->>Eye: Resolve model configuration
    Eye-->>M: Model specification
    M->>M: Preprocess frame
    M->>RT: Run inference
    RT-->>M: Raw result
    M->>M: Postprocess and normalize
    M-->>DM: Detection list
    DM-->>PE: DetectionResult
    PE->>TM: Update(frame, detections)
    TM->>TM: Associate objects
    TM->>TM: Update tracking state
    TM-->>PE: TrackObservation list
    PE->>RM: Merge detection and tracking
    RM-->>PE: ProcessingResult
```

## SD-004 API 추론 (P1)
FR-API, FR-INF, FR-RES.

```mermaid
sequenceDiagram
    participant PE as PipelineEngine
    participant SM as SemanticAnalysisModule
    participant AM as AsyncInferenceManager
    participant Q as RequestQueue
    participant W as InferenceWorker
    participant M as RemoteMisa
    participant Eye as ShinigamiEye
    participant API as External API
    participant RM as ResultManager
    PE->>SM: Analyze(frame, track)
    SM->>SM: Prepare request
    SM->>AM: Submit(request)
    AM->>AM: Validate transmission policy
    alt Transmission prohibited or queue full
        AM-->>SM: Rejected
        SM-->>PE: Skipped
    else Accepted
        AM->>Q: Enqueue request
        AM-->>SM: Accepted(request_id)
        SM-->>PE: PENDING
        par Real-time processing
            PE->>PE: Process subsequent frames
        and Asynchronous inference
            W->>Q: Dequeue request
            Q-->>W: AnalysisRequest
            W->>M: Analyze(request)
            M->>Eye: Resolve API model
            loop Retry while policy and deadline allow
                M->>API: HTTPS request
                API-->>M: Response or error
            end
            alt Successful response
                M->>M: Normalize response
                M-->>W: AnalysisResult
                W->>RM: Accept result
                alt Valid session and target and freshness
                    RM->>RM: Update analysis state
                else Invalid or expired result
                    RM->>RM: Reject state update
                end
            else Terminal failure
                M-->>W: InferenceError
                W->>RM: Record failure
            end
        end
    end
```

## SD-005 탐지/추적/분리 (P0-P1)
FR-PRC-DET, FR-PRC-TRK, FR-PRC-SEG.

```mermaid
sequenceDiagram
    participant PE as PipelineEngine
    participant DM as DetectionModule
    participant YOLO as UltralyticsMisa
    participant TM as TrackingModule
    participant BT as ByteTrackAdapter
    participant SM as SegmentationModule
    participant SAM as SAM2Misa
    participant RM as ResultManager
    PE->>DM: Process(frame)
    DM->>YOLO: Detect(frame)
    YOLO-->>DM: Bounding boxes
    DM-->>PE: Detections
    PE->>TM: Update(frame, detections)
    TM->>BT: Associate detections
    BT-->>TM: Track IDs and positions
    TM-->>PE: TrackObservations
    opt Segmentation enabled
        PE->>SM: Segment(frame, targets)
        SM->>SAM: Generate masks
        SAM-->>SM: Object masks
        SM->>SM: Map to source coordinates
        SM-->>PE: SegmentationResult
    end
    PE->>RM: Merge results
    RM-->>PE: ProcessingResult
```

SAM 2.1은 예시이며 YOLO-Seg 경로는 단일 추론에서 탐지와 마스크를 함께 얻을 수 있다.

## SD-006 혼합 추론 (P1)

```mermaid
sequenceDiagram
    participant FM as FrameManager
    participant PE as PipelineEngine
    participant LM as LocalMisa
    participant TM as TrackingModule
    participant AM as AsyncInferenceManager
    participant RM as RemoteMisa
    participant API as External API
    participant Result as ResultManager
    participant Out as OutputRouter
    par Real-time pipeline
        loop Each processed frame
            FM-->>PE: Frame N
            PE->>LM: Object detection
            LM-->>PE: Detections
            PE->>TM: Update tracks
            TM-->>PE: Track observations
            PE->>Result: Update current result
            opt Analysis interval or trigger reached
                PE->>AM: Submit semantic analysis
                AM-->>PE: Accepted or skipped
            end
            Result-->>PE: Latest valid result
            PE->>Out: Publish frame N
        end
    and Independent analysis worker
        loop While running
            AM->>RM: Analyze queued frame
            RM->>API: Request
            API-->>RM: Response
            RM-->>AM: AnalysisResult
            AM->>Result: Apply valid result
        end
    end
```

장시간 로컬 VLM도 비동기 경로를 사용할 수 있다. 실제 지연 시간은 미측정.

## SD-007 출력 (P0-P1; 저장 P2)
FR-VID, FR-IMG, FR-DAT, FR-EVT, FR-STG.

```mermaid
sequenceDiagram
    participant PE as PipelineEngine
    participant OR as OutputRouter
    participant VO as VideoOutputAdapter
    participant IO as ImageOutputAdapter
    participant DO as MetadataOutputAdapter
    participant EO as EventOutputAdapter
    participant MTX as MediaMTX
    participant ST as StorageAdapter
    participant Client as Consumer
    PE->>OR: ProcessingResult and FrameRef
    par Video output
        OR->>VO: Publish frame and results
        VO->>VO: Render overlay
        VO->>VO: Encode H.264
        VO->>MTX: Publish RTSP
        MTX-->>Client: Video stream
    and Image output
        OR->>IO: Generate image
        IO->>IO: Crop or apply mask
        IO-->>Client: JPEG / PNG
    and Metadata output
        OR->>DO: Serialize result
        DO-->>Client: JSON / WebSocket
    and Event output
        OR->>EO: Publish events
        EO-->>Client: Event
    and Optional persistence
        OR->>ST: Store selected results
        ST-->>OR: Artifact reference
    end
```

## SD-008 입력 연결 복구 (P1)
FR-INP-REC, FR-RES.

```mermaid
sequenceDiagram
    participant MTX as MediaMTX
    participant Input as InputAdapter
    participant App as MisaApplication
    participant PE as PipelineEngine
    participant FM as FrameManager
    participant AM as AsyncInferenceManager
    participant RM as ResultManager
    MTX--xInput: Stream disconnected
    Input->>App: ConnectionLost
    App->>App: RECONNECTING
    App->>PE: Pause processing
    loop Until successful or retry limit
        Input->>MTX: Reconnect
        MTX-->>Input: Connection result
    end
    alt Reconnection successful
        alt Tracking continuity not guaranteed
            App->>AM: Cancel old session requests
            App->>FM: Clear old frames
            App->>PE: Reset stateful modules
            App->>RM: Invalidate old session
            App->>App: Create new session
        end
        App->>PE: Resume
        App->>App: RUNNING
    else Reconnection failed
        App->>PE: Shutdown
        App->>App: Release resources
        App->>App: ERROR
    end
```

## SD-009 종료 (P0)
FR-CTL.

```mermaid
sequenceDiagram
    actor Operator
    participant App as MisaApplication
    participant Input as InputAdapter
    participant FM as FrameManager
    participant PE as PipelineEngine
    participant AM as AsyncInferenceManager
    participant M as Misa
    participant OR as OutputRouter
    participant ST as StorageAdapter
    Operator->>App: Stop
    App->>App: STOPPING
    App->>Input: Stop receiving frames
    App->>PE: Stop scheduling
    App->>AM: Reject new requests
    App->>AM: Drain or cancel pending requests
    AM-->>App: Workers stopped
    App->>PE: Shutdown modules
    PE-->>App: Processing stopped
    App->>OR: Flush and close outputs
    opt Persistence enabled
        App->>ST: Flush pending writes
        App->>ST: Close storage
    end
    App->>M: Release inference resources
    App->>FM: Release frame buffers
    App->>Input: Close connection
    App->>App: IDLE
    App-->>Operator: Stopped
```

## 공통 정책 및 근거
실시간 경로와 장시간 추론 경로 분리, 선택적 출력/저장, 세션 및 프레임 연계, 제한된 큐와 재시도. 스레드 구성, 큐 크기, 메서드 시그니처와 종료 deadline은 미확정. 설계 모델이며 실제 실행 시험이 아니다.

[OMG UML](https://www.omg.org/spec/UML/2.5.1/), [Mermaid](https://mermaid.js.org/syntax/sequenceDiagram.html), [GStreamer](https://gstreamer.freedesktop.org/documentation/application-development/), [MediaMTX](https://mediamtx.org/docs/kickoff/introduction), [Python asyncio](https://docs.python.org/3/library/asyncio.html), [Class Diagram](class-diagram.md).
