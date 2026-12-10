#include "c1_c2_logic.h"

#include <cstdio>
#include <cstring>

namespace parking_c1c2 {

LaneTracker::LaneTracker(const LaneConfig& cfg) : cfg_(cfg) {
    if (cfg_.exit_cm < cfg_.enter_cm) {
        cfg_.exit_cm = cfg_.enter_cm;
    }
    active_request_id_[0] = '\0';
    for (size_t i = 0; i < kMaxSeenRequests; ++i) {
        seen_[i].request_id[0] = '\0';
        seen_[i].seen_ms = 0;
    }
}

void LaneTracker::generateRequestId(uint32_t seq, uint32_t now_ms, char* out, size_t out_len) const {
    // Mã định danh lượt gọn nhẹ để chống gửi lặp mà không cần thư viện ngoài
    uint32_t h = 2166136261u;
    const char* g = cfg_.gate ? cfg_.gate : "LN";
    for (size_t i = 0; g[i] != '\0'; ++i) {
        h ^= static_cast<uint8_t>(g[i]);
        h *= 16777619u;
    }
    h ^= seq;
    h *= 16777619u;
    h ^= now_ms;
    h *= 16777619u;

    std::snprintf(out, out_len, "%s-%06lu-%08lx",
                  g,
                  static_cast<unsigned long>(seq),
                  static_cast<unsigned long>(h));
}

bool LaneTracker::isDuplicateAndRecord(const char* request_id, uint32_t now_ms) {
    if (!request_id || request_id[0] == '\0') {
        return false;
    }

    for (size_t i = 0; i < kMaxSeenRequests; ++i) {
        if (seen_[i].request_id[0] != '\0' &&
            std::strncmp(seen_[i].request_id, request_id, sizeof(seen_[i].request_id)) == 0) {
            uint32_t elapsed = now_ms - seen_[i].seen_ms;
            if (elapsed <= cfg_.dedup_window_ms) {
                seen_[i].seen_ms = now_ms;
                return true;
            }
        }
    }

    std::snprintf(seen_[seen_write_idx_].request_id,
                  sizeof(seen_[seen_write_idx_].request_id),
                  "%s",
                  request_id);
    seen_[seen_write_idx_].seen_ms = now_ms;
    seen_write_idx_ = (seen_write_idx_ + 1) % kMaxSeenRequests;
    return false;
}

bool LaneTracker::registerExternalRequest(const char* request_id, uint32_t now_ms) {
    if (isDuplicateAndRecord(request_id, now_ms)) {
        ++suppressed_count_;
        return false;
    }
    return true;
}

C1TriggerEvent LaneTracker::emitOnce(uint32_t now_ms, const char* reason) {
    C1TriggerEvent ev;
    ev.gate = cfg_.gate;
    ev.timestamp_ms = now_ms;
    ev.reason = reason;

    if (c1_state_ == C1ZoneState::TRIGGERED && active_request_id_[0] != '\0') {
        ++suppressed_count_;
        ev.emitted = false;
        return ev;
    }

    uint32_t next_seq = emitted_count_ + 1;
    char req_id[24] = {0};
    generateRequestId(next_seq, now_ms, req_id, sizeof(req_id));

    if (isDuplicateAndRecord(req_id, now_ms)) {
        ++suppressed_count_;
        ev.emitted = false;
        ev.duplicate = true;
        return ev;
    }

    emitted_count_ = next_seq;
    c1_state_ = C1ZoneState::TRIGGERED;
    passage_state_ = PassageState::AWAITING_C2;
    state_since_ms_ = now_ms;
    has_state_timer_ = true;
    std::snprintf(active_request_id_, sizeof(active_request_id_), "%s", req_id);

    ev.emitted = true;
    ev.seq = next_seq;
    std::snprintf(ev.request_id, sizeof(ev.request_id), "%s", req_id);
    return ev;
}

C1TriggerEvent LaneTracker::stepC1Distance(float distance_cm, uint32_t now_ms) {
    C1TriggerEvent none;
    none.gate = cfg_.gate;
    none.timestamp_ms = now_ms;

    const bool in_zone = (distance_cm > 0.0f) && (distance_cm <= cfg_.enter_cm);
    const bool out_zone = (distance_cm >= cfg_.exit_cm);

    switch (c1_state_) {
        case C1ZoneState::CLEAR: {
            if (in_zone) {
                c1_state_ = C1ZoneState::DEBOUNCING;
                state_since_ms_ = now_ms;
                has_state_timer_ = true;
            }
            return none;
        }

        case C1ZoneState::DEBOUNCING: {
            if (!in_zone) {
                // Xe lùi ra hoặc nhiễu thoáng qua trước khi đủ thời gian ổn định -> hủy
                c1_state_ = C1ZoneState::CLEAR;
                has_state_timer_ = false;
                return none;
            }
            if (has_state_timer_ && (now_ms - state_since_ms_) >= cfg_.detect_stable_ms) {
                return emitOnce(now_ms, "C1_STABLE_DETECT");
            }
            return none;
        }

        case C1ZoneState::TRIGGERED: {
            // Đã phát 1 trigger cho lượt này: dù xe dừng trước C1 hay dao động trong vùng trễ
            // [enter_cm, exit_cm), KHÔNG phát thêm trigger mới.
            if (out_zone) {
                c1_state_ = C1ZoneState::LEAVING;
                state_since_ms_ = now_ms;
                has_state_timer_ = true;
            }
            return none;
        }

        case C1ZoneState::LEAVING: {
            if (!out_zone) {
                // Xe nhả rồi lùi/tiến vào lại vùng trễ trước khi rời hẳn -> giữ cùng lượt, không nhân đôi
                ++reversing_events_;
                c1_state_ = C1ZoneState::TRIGGERED;
                state_since_ms_ = now_ms;
                has_state_timer_ = true;
                return none;
            }
            if (has_state_timer_ && (now_ms - state_since_ms_) >= cfg_.clear_hold_ms) {
                // Xe đã rời hẳn vùng C1 đủ lâu -> mở khóa đón xe tiếp theo
                c1_state_ = C1ZoneState::CLEAR;
                has_state_timer_ = false;
                active_request_id_[0] = '\0';
            }
            return none;
        }
    }

    return none;
}

C1TriggerEvent LaneTracker::stepC1Digital(bool active, uint32_t now_ms) {
    return stepC1Distance(active ? 20.0f : 999.0f, now_ms);
}

C2Result LaneTracker::onC2Passed(uint32_t now_ms) {
    C2Result res;
    res.timestamp_ms = now_ms;
    res.from_state = passage_state_;
    res.to_state = passage_state_;
    std::snprintf(res.active_request_id, sizeof(res.active_request_id), "%s", active_request_id_);

    if (passage_state_ == PassageState::AWAITING_C2) {
        passage_state_ = PassageState::PASSED;
        res.accepted = true;
        res.to_state = PassageState::PASSED;
        res.note = "C2_CONFIRMED";
        return res;
    }

    ++suppressed_count_;
    res.accepted = false;
    res.note = "IGNORED_NO_ACTIVE_PASSAGE";
    return res;
}

void LaneTracker::onVehicleReversedBeforeC2(uint32_t now_ms) {
    ++reversing_events_;
    passage_state_ = PassageState::IDLE;
    active_request_id_[0] = '\0';
    if (c1_state_ == C1ZoneState::TRIGGERED) {
        c1_state_ = C1ZoneState::LEAVING;
        state_since_ms_ = now_ms;
        has_state_timer_ = true;
    }
}

}  // namespace parking_c1c2