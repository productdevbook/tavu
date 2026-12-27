#include <stdint.h>

static uint32_t mix(uint32_t value, uint32_t salt) {
    uint32_t result = value * 1664525u + salt;
    return result ^ (result >> 7);
}

__attribute__((export_name("aggregate")))
uint32_t aggregate(uint32_t count) {
    uint32_t result = 5;
    for (uint32_t i = 0; i < count; ++i) {
        result = mix(result, i);
    }
    return result;
}
