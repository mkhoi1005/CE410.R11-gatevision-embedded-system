#pragma once

#include cstddef
#include cstdint

namespace parking_c1c2 {

enum class C1ZoneState  uint8_t {
    CLEAR = 0,        Không có xe trong vùng C1 (sẵn sàng đón lượt mới)
    DEBOUNCING,       Có tín hiệu C1, chờ đủ thời gian ổn định
    TRIGGERED,        Đã phát 1 trigger hợp lệ cho lượt hiện tại (khóa lặp)
    LEAVING           Tín hiệu C1 đã nhả, chờ đủ thời gian xác nhận rời hẳn
};

enum class PassageState  uint8_t {
    IDLE = 0,         Chưa có lượt đang chờ qua C2
    AWAITING_C2,      Đã kích hoạt C1, đang chờ C2 báo xe qua hẳn
    PASSED            C2 đã báo xe qua hẳn
};

struct LaneConfig {
    const char gate = IN;         IN hoặc OUT
    float enter_cm = 40.0f;          Ngưỡng vào vùng C1
    float exit_cm = 50.0f;           Ngưỡng rời vùng C1 ( enter_cm tạo hysteresis)
    uint32_t detect_stable_ms = 250;
    uint32_t clear_hold_ms = 350;    Khoảng trống tối thiểu tách 2 xe sát nhau
    uint32_t dedup_window_ms = 5000;
};

struct C1TriggerEvent {
    bool emitted = false;            true nếu vừa sinh 1 trigger mới (tương ứng 1 phiên)
    bool duplicate = false;          true nếu bị chặn do trùng request_id
    uint32_t seq = 0;
    uint32_t timestamp_ms = 0;
    char request_id[24] = {0};
    const char gate = IN;
    const char reason = ;
};

struct C2Result {
    bool accepted = false;
    uint32_t timestamp_ms = 0;
    PassageState from_state = PassageStateIDLE;
    PassageState to_state = PassageStateIDLE;
    char active_request_id[24] = {0};
    const char note = ;
};

struct SeenRequestEntry {
    char request_id[24] = {0};
    uint32_t seen_ms = 0;
};

class LaneTracker {
public
    static constexpr size_t kMaxSeenRequests = 64;

    explicit LaneTracker(const LaneConfig& cfg);

     Cập nhật C1 bằng khoảng cách (cm); nếu dùng cảm biến số 01 thì gọi stepC1Digital()
    C1TriggerEvent stepC1Distance(float distance_cm, uint32_t now_ms);
    C1TriggerEvent stepC1Digital(bool active, uint32_t now_ms);

     Kiểm tra chống trùng khi nhận request_id từ bên ngoài
    bool registerExternalRequest(const char request_id, uint32_t now_ms);

     C2 báo xe đã qua hẳn thanh chắn (không tạo phiên mới)
    C2Result onC2Passed(uint32_t now_ms);

     Ghi nhận xe đã kích hoạt C1 nhưng lùi ra khỏi cổng trước khi qua C2
    void onVehicleReversedBeforeC2(uint32_t now_ms);

    C1ZoneState c1State() const { return c1_state_; }
    PassageState passageState() const { return passage_state_; }
    uint32_t emittedCount() const { return emitted_count_; }
    uint32_t suppressedCount() const { return suppressed_count_; }
    uint32_t reversingEvents() const { return reversing_events_; }
    const char activeRequestId() const { return active_request_id_; }

private
    LaneConfig cfg_;
    C1ZoneState c1_state_ = C1ZoneStateCLEAR;
    PassageState passage_state_ = PassageStateIDLE;

    uint32_t state_since_ms_ = 0;
    bool has_state_timer_ = false;

    uint32_t emitted_count_ = 0;
    uint32_t suppressed_count_ = 0;
    uint32_t reversing_events_ = 0;

    char active_request_id_[24] = {0};
    SeenRequestEntry seen_[kMaxSeenRequests];
    size_t seen_write_idx_ = 0;

    void generateRequestId(uint32_t seq, uint32_t now_ms, char out, size_t out_len) const;
    bool isDuplicateAndRecord(const char request_id, uint32_t now_ms);
    C1TriggerEvent emitOnce(uint32_t now_ms, const char reason);
};

}   namespace parking_c1c2