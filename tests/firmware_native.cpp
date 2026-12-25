#include "protocol.h"
#include <cassert>
#include <iostream>
#include <iomanip>
#include <string>
#include <vector>

struct FakeOutput : syntkey::Output {
    uint8_t state = 3;
    std::string typed;
    int releases = 0;
    int stopAfter = -1;
    int failAfter = -1;
    uint8_t flags() override { return state; }
    bool character(uint8_t c) override {
        if (int(typed.size()) == failAfter) return false;
        typed += char(c);
        if (int(typed.size()) == stopAfter) state = 0;
        return true;
    }
    bool chord(uint8_t modifiers, uint8_t usage) override { lastModifiers = modifiers; return character(usage); }
    uint8_t lastModifiers = 0;
    bool key(uint8_t k) override { return character(k); }
    bool release() override { ++releases; return true; }
    bool control(bool enabled) override {
        state = (state & syntkey::USB_READY) | (enabled ? syntkey::ARMED : 0);
        return true;
    }
};

void tests() {
    syntkey::Controller controller;
    FakeOutput output;
    uint8_t response[7];
    std::vector<uint8_t> text{3, 2, 1, 0, 'H', 'i'};
    auto run = [&] { controller.process(text.data(), text.size(), output, response); };
    output.state = 1;
    run();
    assert(response[4] == syntkey::NOT_ARMED && output.typed.empty());
    output.state = 3;
    run();
    assert(response[4] == syntkey::STALE_ID && output.typed.empty());
    text[2] = 2;
    run();
    assert(response[4] == syntkey::OK && response[6] == 2 && output.typed == "Hi");
    run();
    assert(response[4] == syntkey::STALE_ID && output.typed == "Hi");
    controller.reset();
    output.typed.clear();
    text.push_back(0xff);
    run();
    assert(response[4] == syntkey::BAD_PAYLOAD && output.typed.empty());
    text.pop_back();
    output.stopAfter = 1;
    run();
    assert(response[4] == syntkey::USB_UNAVAILABLE && response[6] == 1 && output.typed == "H");
    assert(output.releases == 1);
    controller.reset();
    output = FakeOutput{};
    output.failAfter = 1;
    run();
    assert(response[4] == syntkey::OUTPUT_FAILED && response[6] == 1);
    assert(output.releases == 1);
    controller.reset();
    output = FakeOutput{};
    output.state = 1;
    uint8_t release[] = {3, 4, 1, 0};
    controller.process(release, sizeof(release), output, response);
    assert(response[4] == syntkey::OK && output.releases == 1);
    for (unsigned key = 0; key < 256; ++key) {
        uint8_t frame[] = {3, 3, 1, 0, uint8_t(key)};
        bool expected = (key >= 0x28 && key <= 0x2b) || (key >= 0x4f && key <= 0x52);
        assert((syntkey::validate(frame, sizeof(frame)) == syntkey::OK) == expected);
    }
    std::vector<uint8_t> frame(21, 'A');
    frame[0] = 3; frame[1] = 2; frame[2] = 1; frame[3] = 0;
    assert(syntkey::validate(frame.data(), frame.size()) == syntkey::BAD_FRAME);
    for (size_t size = 0; size < 4; ++size)
        assert(syntkey::validate(frame.data(), size) == syntkey::BAD_FRAME);

    controller.reset();
    output = FakeOutput{};
    output.state = syntkey::USB_READY;
    uint8_t control[] = {3, 5, 1, 0, 1};
    controller.process(control, sizeof(control), output, response);
    assert(response[4] == syntkey::OK && response[5] == 3 && response[6] == 0);
    assert(output.typed.empty());
    control[2] = 2; control[4] = 0;
    controller.process(control, sizeof(control), output, response);
    assert(response[4] == syntkey::OK && response[5] == 1);
    control[4] = 1;
    controller.process(control, sizeof(control), output, response);
    assert(response[4] == syntkey::STALE_ID && output.state == 1);
    output.state = 0; control[2] = 3;
    controller.process(control, sizeof(control), output, response);
    assert(response[4] == syntkey::USB_UNAVAILABLE && output.state == 0);
    control[2] = 4; control[4] = 0;
    controller.process(control, sizeof(control), output, response);
    assert(response[4] == syntkey::OK && response[5] == 0);
    control[4] = 2;
    assert(syntkey::validate(control, sizeof(control)) == syntkey::BAD_PAYLOAD);
    control[0] = 1;
    assert(syntkey::validate(control, sizeof(control)) == syntkey::BAD_VERSION);

    controller.reset(); output = FakeOutput{};
    uint8_t chord[] = {3, 6, 1, 0, 8, 0x28};
    controller.process(chord, sizeof(chord), output, response);
    assert(response[4] == syntkey::OK && response[6] == 1 && output.lastModifiers == 8);
    assert(output.typed.size() == 1 && output.typed[0] == 0x28);
    controller.process(chord, sizeof(chord), output, response);
    assert(response[4] == syntkey::STALE_ID && output.typed.size() == 1);
    output.state = 1; chord[2] = 2;
    controller.process(chord, sizeof(chord), output, response);
    assert(response[4] == syntkey::NOT_ARMED && output.typed.size() == 1);
    chord[4] = 0x80;
    assert(syntkey::validate(chord, sizeof(chord)) == syntkey::BAD_PAYLOAD);
    chord[4] = 8; chord[5] = 0xe0;
    assert(syntkey::validate(chord, sizeof(chord)) == syntkey::BAD_PAYLOAD);
}

int main(int argc, char**) {
    if (argc == 1) { tests(); return 0; }
    // Test-only wire adapter: real controller, fake USB; each line is a hex frame.
    syntkey::Controller controller;
    FakeOutput output;
    std::string line;
    while (std::getline(std::cin, line)) {
        std::vector<uint8_t> frame;
        for (size_t i = 0; i < line.size(); i += 2)
            frame.push_back(std::stoul(line.substr(i, 2), nullptr, 16));
        uint8_t response[7];
        controller.process(frame.data(), frame.size(), output, response);
        for (uint8_t b : response) std::cout << std::hex << std::setfill('0') << std::setw(2) << unsigned(b);
        std::cout << '\n';
    }
}
