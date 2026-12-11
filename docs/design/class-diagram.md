# MISA-CD — UML Class Diagram

Version: 0.0.1 | Status: Design draft

## 1. 전체 구조

```mermaid
classDiagram
    direction TB
    class MisaApplication
    class PipelineEngine
    class FrameManager
    class ResultManager
    class OutputRouter
    class MetricsCollector
    class PipelineConfig
    class InputAdapter {
        <<interface>>
    }
    class ProcessingModule {
        <<interface>>
    }
    class OutputAdapter {
        <<interface>>
    }
    class Misa {
        <<interface>>
    }
    class ShinigamiEye
    class GStreamerInputAdapter
    class DetectionModule
    class TrackingModule
    class SegmentationModule
    class SemanticAnalysisModule
    class LocalMisa
    class RemoteMisa
    class VideoOutputAdapter
    class ImageOutputAdapter
    class MetadataOutputAdapter
    MisaApplication *-- PipelineEngine
    MisaApplication *-- FrameManager
    MisaApplication *-- ResultManager
    MisaApplication *-- OutputRouter
    MisaApplication *-- MetricsCollector
    MisaApplication --> InputAdapter
    PipelineEngine --> PipelineConfig
    PipelineEngine --> FrameManager
    PipelineEngine --> ResultManager
    PipelineEngine o-- ProcessingModule
    InputAdapter <|.. GStreamerInputAdapter
    ProcessingModule <|.. DetectionModule
    ProcessingModule <|.. TrackingModule
    ProcessingModule <|.. SegmentationModule
    ProcessingModule <|.. SemanticAnalysisModule
    DetectionModule ..> Misa
    SegmentationModule ..> Misa
    SemanticAnalysisModule ..> Misa
    Misa <|-- LocalMisa
    Misa <|-- RemoteMisa
    Misa "1" o-- "0..*" ShinigamiEye : provides
    OutputRouter o-- OutputAdapter
    OutputRouter --> ResultManager
    OutputAdapter <|.. VideoOutputAdapter
    OutputAdapter <|.. ImageOutputAdapter
    OutputAdapter <|.. MetadataOutputAdapter
```

## 2. Core / Pipeline

```mermaid
classDiagram
    class MisaApplication {
        -Session session
        -PipelineEngine engine
        -FrameManager frame_manager
        -InputAdapter input_adapter
        -OutputRouter output_router
        +initialize()
        +start()
        +stop()
        +restart()
        +get_status() ApplicationState
    }
    class PipelineEngine {
        -PipelineConfig config
        -ModuleRegistry registry
        -PipelineScheduler scheduler
        -ResultManager result_manager
        +initialize()
        +validate()
        +execute(Frame frame) ProcessingResult
        +reset()
        +shutdown()
    }
    class PipelineConfig {
        +str pipeline_id
        +str version
        +list stages
        +validate() bool
    }
    class StageConfig {
        +str stage_id
        +str module_type
        +str misa_id
        +str eye_id
        +list dependencies
        +int interval_ms
        +bool enabled
        +str failure_policy
    }
    class ModuleRegistry {
        -dict factories
        +register()
        +create() ProcessingModule
        +list_modules() list
    }
    class PipelineScheduler {
        -list execution_order
        +resolve_dependencies()
        +schedule()
        +cancel()
    }
    class FrameManager {
        -int capacity
        -Queue buffer
        -str overflow_policy
        +push(Frame frame)
        +pop() Frame
        +get_latest() Frame
        +clear()
    }
    class ProcessingModule {
        <<interface>>
        +initialize()
        +process(ProcessingContext context) ModuleResult
        +reset()
        +shutdown()
    }
    class ResultManager {
        +merge(ModuleResult result)
        +get_result() ProcessingResult
        +update_object_state()
        +invalidate_session()
        +clear()
    }
    MisaApplication *-- PipelineEngine
    MisaApplication *-- FrameManager
    PipelineEngine --> PipelineConfig
    PipelineConfig *-- "1..*" StageConfig
    PipelineEngine *-- ModuleRegistry
    PipelineEngine *-- PipelineScheduler
    PipelineEngine o-- "1..*" ProcessingModule
    PipelineEngine --> ResultManager
    PipelineScheduler --> StageConfig
    ModuleRegistry ..> ProcessingModule : creates
```

## 3. Processing modules

```mermaid
classDiagram
    class ProcessingModule {
        <<interface>>
        +initialize()
        +process(ProcessingContext context) ModuleResult
        +reset()
        +shutdown()
    }
    class DetectionModule {
        -DetectionMisa provider
        -float confidence_threshold
        +process(ProcessingContext context) ModuleResult
    }
    class TrackingModule {
        -Tracker tracker
        +process(ProcessingContext context) ModuleResult
        +reset()
    }
    class SegmentationModule {
        -SegmentationMisa provider
        +process(ProcessingContext context) ModuleResult
    }
    class SemanticAnalysisModule {
        -SemanticMisa provider
        -int interval_ms
        +process(ProcessingContext context) ModuleResult
    }
    class ClassificationModule {
        +process(ProcessingContext context) ModuleResult
    }
    class PoseEstimationModule {
        +process(ProcessingContext context) ModuleResult
    }
    class RenderingModule {
        +draw_boxes()
        +draw_masks()
        +draw_tracks()
        +draw_metadata()
        +process(ProcessingContext context) ModuleResult
    }
    class Tracker {
        <<interface>>
        +update() list~TrackObservation~
        +reset()
    }
    class ByteTrackAdapter
    class BoTSORTAdapter
    class OCSORTAdapter
    ProcessingModule <|.. DetectionModule
    ProcessingModule <|.. TrackingModule
    ProcessingModule <|.. SegmentationModule
    ProcessingModule <|.. SemanticAnalysisModule
    ProcessingModule <|.. ClassificationModule
    ProcessingModule <|.. PoseEstimationModule
    ProcessingModule <|.. RenderingModule
    TrackingModule --> Tracker
    Tracker <|.. ByteTrackAdapter
    Tracker <|.. BoTSORTAdapter
    Tracker <|.. OCSORTAdapter
```

Tracker는 상태형 별도 계약이다. 분류 및 자세 추정은 확장 후보.

## 4. Inference (Misa / ShinigamiEye)

```mermaid
classDiagram
    class Misa {
        <<interface>>
        +initialize()
        +get_capabilities() list
        +health_check() bool
        +shutdown()
    }
    class ShinigamiEye {
        +UUID eye_id
        +UUID misa_id
        +str name
        +str version
        +str task_type
        +str model_uri
        +str license
        +dict configuration
    }
    class LocalMisa {
        <<abstract>>
        +load_model()
        +unload_model()
    }
    class RemoteMisa {
        <<abstract>>
        +connect()
        +authenticate()
    }
    class DetectionMisa {
        <<interface>>
        +detect(Frame frame) list~Detection~
    }
    class SegmentationMisa {
        <<interface>>
        +segment(SegmentationRequest request) list~Segmentation~
    }
    class SemanticMisa {
        <<interface>>
        +analyze(AnalysisRequest request) AnalysisResult
    }
    class UltralyticsMisa
    class ONNXMisa
    class RemoteDetector
    class YOLOSegMisa
    class SAM2Misa
    class RemoteSegmentationMisa
    class QwenVLMisa
    class OpenAIMisa
    class GeminiMisa
    Misa "1" o-- "0..*" ShinigamiEye : provides
    Misa <|.. LocalMisa
    Misa <|.. RemoteMisa
    Misa <|-- DetectionMisa
    Misa <|-- SegmentationMisa
    Misa <|-- SemanticMisa
    DetectionMisa <|.. UltralyticsMisa
    DetectionMisa <|.. ONNXMisa
    DetectionMisa <|.. RemoteDetector
    SegmentationMisa <|.. YOLOSegMisa
    SegmentationMisa <|.. SAM2Misa
    SegmentationMisa <|.. RemoteSegmentationMisa
    SemanticMisa <|.. QwenVLMisa
    SemanticMisa <|.. OpenAIMisa
    SemanticMisa <|.. GeminiMisa
    LocalMisa <|-- UltralyticsMisa
    LocalMisa <|-- ONNXMisa
    LocalMisa <|-- YOLOSegMisa
    LocalMisa <|-- SAM2Misa
    LocalMisa <|-- QwenVLMisa
    RemoteMisa <|-- RemoteDetector
    RemoteMisa <|-- RemoteSegmentationMisa
    RemoteMisa <|-- OpenAIMisa
    RemoteMisa <|-- GeminiMisa
```

기능별 포트와 로컬/원격 구분은 독립적인 축이다. Python Protocol/ABC 또는 조합 방식 중 상세 구현은 미확정이며 위 관계가 다중 상속을 강제하지 않는다. ShinigamiEye는 모델 정의/참조이며 실제 추론 연산은 Misa가 런타임에 위임한다.

## 5. Domain

```mermaid
classDiagram
    class Session {
        +UUID session_id
        +UUID stream_id
        +str status
        +datetime started_at
        +datetime ended_at
    }
    class Frame {
        +UUID frame_id
        +UUID session_id
        +int sequence_number
        +int pts_ns
        +int width
        +int height
        +str pixel_format
        +FrameBuffer data
    }
    class BoundingBox {
        +float x_min
        +float y_min
        +float x_max
        +float y_max
        +get_width() float
        +get_height() float
        +validate() bool
    }
    class Detection {
        +UUID detection_id
        +UUID frame_id
        +int class_id
        +str class_name
        +float confidence
    }
    class Track {
        +UUID track_uid
        +UUID session_id
        +int local_track_id
        +str state
        +datetime first_seen_at
        +datetime last_seen_at
    }
    class TrackObservation {
        +UUID frame_id
        +UUID track_uid
        +UUID detection_id
        +str position_source
    }
    class Segmentation {
        +UUID segmentation_id
        +UUID frame_id
        +UUID track_uid
        +Mask mask
        +str coordinate_space
    }
    class AnalysisRequest {
        +UUID request_id
        +UUID session_id
        +UUID frame_id
        +UUID track_uid
        +UUID eye_id
        +str task_type
        +datetime deadline
    }
    class AnalysisResult {
        +UUID result_id
        +UUID request_id
        +UUID eye_id
        +UUID misa_id
        +dict result_data
        +datetime completed_at
    }
    class ProcessingContext {
        +Frame frame
        +dict stage_results
        +dict shared_state
        +get_result(str stage_id)
    }
    class ModuleResult {
        +str stage_id
        +str status
        +dict data
        +float elapsed_ms
    }
    class ProcessingResult {
        +UUID session_id
        +UUID frame_id
        +list detections
        +list tracks
        +list segmentations
        +list analyses
        +dict metadata
    }
    Session "1" --> "0..*" Frame
    Session "1" --> "0..*" Track
    Detection *-- BoundingBox
    TrackObservation *-- BoundingBox
    Track "1" --> "0..*" TrackObservation
    Frame "1" --> "0..*" Detection
    Frame "1" --> "0..*" Segmentation
    AnalysisRequest "1" --> "0..1" AnalysisResult
    ProcessingContext --> Frame
    ProcessingContext o-- ModuleResult
    ProcessingResult o-- Detection
    ProcessingResult o-- TrackObservation
    ProcessingResult o-- Segmentation
    ProcessingResult o-- AnalysisResult
```

ERD와 일관되게 frame_id/track_uid를 UUID로 통일하고 순번/local_track_id는 별도 정수로 유지했다. 세부 DTO 및 nullable 여부는 ERD를 따른다.

## 6. Input / Output

```mermaid
classDiagram
    class InputAdapter {
        <<interface>>
        +open()
        +read() Frame
        +get_status()
        +close()
    }
    class GStreamerInputAdapter {
        -str source_uri
        -pipeline
        -appsink
        +open()
        +read() Frame
        +reconnect()
        +close()
    }
    class FileInputAdapter {
        +open()
        +read() Frame
        +close()
    }
    class OutputRouter {
        -list adapters
        +register(OutputAdapter adapter)
        +publish(ProcessingResult result)
        +shutdown()
    }
    class OutputAdapter {
        <<interface>>
        +initialize()
        +publish(ProcessingResult result)
        +close()
    }
    class VideoOutputAdapter {
        -str output_uri
        -pipeline
        -appsrc
        +encode()
        +publish(ProcessingResult result)
    }
    class ImageOutputAdapter {
        +encode()
        +publish(ProcessingResult result)
    }
    class MetadataOutputAdapter {
        +serialize()
        +publish(ProcessingResult result)
    }
    class EventOutputAdapter
    class StorageAdapter
    class MediaMTX {
        <<external system>>
    }
    InputAdapter <|.. GStreamerInputAdapter
    InputAdapter <|.. FileInputAdapter
    OutputRouter o-- "1..*" OutputAdapter
    OutputAdapter <|.. VideoOutputAdapter
    OutputAdapter <|.. ImageOutputAdapter
    OutputAdapter <|.. MetadataOutputAdapter
    OutputAdapter <|.. EventOutputAdapter
    OutputAdapter <|.. StorageAdapter
    GStreamerInputAdapter ..> MediaMTX : subscribes
    VideoOutputAdapter ..> MediaMTX : publishes
```

MediaMTX는 외부 시스템이다. 실제 영상 출력에는 원본/처리된 프레임 참조가 함께 전달되어야 하며 시그니처는 상세 구현에서 확정한다.

## 7. Async inference

```mermaid
classDiagram
    class AsyncInferenceManager {
        -RequestQueue queue
        -dict pending_requests
        -list workers
        +submit(AnalysisRequest request)
        +cancel(UUID request_id)
        +cancel_session(UUID session_id)
        +shutdown()
    }
    class RequestQueue {
        -int capacity
        -Queue queue
        +enqueue()
        +dequeue()
        +clear()
    }
    class InferenceWorker {
        -Misa provider
        +execute(AnalysisRequest request) AnalysisResult
        +start()
        +stop()
    }
    class RetryPolicy {
        +int max_retries
        +float backoff_seconds
        +should_retry() bool
    }
    class RateLimiter {
        +int max_requests
        +int max_concurrent_requests
        +acquire()
        +release()
    }
    class ResultManager {
        +accept(AnalysisResult result)
        +validate_session() bool
        +validate_freshness() bool
    }
    AsyncInferenceManager *-- RequestQueue
    AsyncInferenceManager *-- "1..*" InferenceWorker
    InferenceWorker --> Misa
    InferenceWorker --> RetryPolicy
    InferenceWorker --> RateLimiter
    InferenceWorker --> ResultManager
```

## 8. 원칙 및 근거
Domain/Application은 외부 구현체에 직접 의존하지 않고, Adapter가 내부 포트를 구현한다. MisaApplication은 composition root. 관계 표기: 상속 <|--, 구현 <|.., 합성 *--, 집합 o--, 연관 -->, 의존 ..>. 설계는 실제 코드 역설계가 아니며 구체적인 시그니처와 생명주기는 구현 시 검증한다.

[OMG UML 2.5.1](https://www.omg.org/spec/UML/2.5.1/), [Mermaid](https://mermaid.js.org/syntax/classDiagram.html), [SDS](../architecture/SDS.md), [ERD](ERD.md).
