// SPDX-License-Identifier: GPL-3.0-only
// Decode the runtime formats with the exact parsers used by Nova Beta.14.
// This adapter owns no files. The caller has already verified the manifest.
#include <nova_skin.h>
#include <nlohmann/json.hpp>
#include <memory>
#include <stdexcept>

namespace {
using Json = nlohmann::json;

Json insets(NovaSkinInsets v) {
    return {int(v.left), int(v.top), int(v.right), int(v.bottom)};
}

Json read_theme(const char* yaml) {
    std::unique_ptr<NovaUITheme, decltype(&nova_ui_theme_free)> theme(
        nova_ui_theme_parse(yaml), nova_ui_theme_free);
    if (!theme) throw std::runtime_error("主题解析失败");
    const auto problems = nova_ui_theme_problems(theme.get());
    if (*problems) throw std::runtime_error(problems);
    auto get = [&](const char* key) { return std::string(nova_ui_theme_get(theme.get(), key)); };
    if (get("layout/mode") != "segmented" || get("layout/candidate_direction") != "vertical")
        throw std::runtime_error("不支持此候选布局");
    Json values;
    int size = 0;
    auto fields = nova_ui_theme_fields(&size);
    for (int i = 0; i < size; ++i)
        values[fields[i].key] = get(fields[i].key);
    for (auto key : {"colors/preedit", "colors/divider", "colors/connector"})
        values[key] = get(key);
    return values;
}

Json read_skin(const char* yaml, const Json& sizes) {
    char message[1024]{};
    std::unique_ptr<NovaSkinSpec, decltype(&nova_skin_spec_free)> skin(
        nova_skin_spec_parse(yaml, message, sizeof(message)), nova_skin_spec_free);
    if (!skin) throw std::runtime_error(message);
    auto spec = skin.get();
    std::vector<NovaSkinImageSize> images;
    for (int i = 0; i < nova_skin_spec_image_count(spec); ++i) {
        auto& wh = sizes.at(nova_skin_spec_image_name(spec, i));
        images.push_back({wh.at(0).get<int>(), wh.at(1).get<int>()});
    }
    NovaUIRegions regions{};
    regions.main_row_rect = regions.panel_rect = {0, 0, 240, 64};
    std::unique_ptr<NovaSkinPlanHandle, decltype(&nova_skin_plan_free)> plan(
        nova_skin_arrange(spec, images.data(), int(images.size()), &regions), nova_skin_plan_free);
    if (!plan) throw std::runtime_error("客户端无法安排九宫格或图层，请检查图片尺寸和切片");
    Json frame = {{"asset", nova_skin_spec_image_name(spec, 0)},
                  {"slice", insets(nova_skin_spec_slice(spec))},
                  {"padding", insets(nova_skin_spec_frame_padding(spec))},
                  {"corner", {0, 0, images[0].width, images[0].height}},
                  {"layout", nova_skin_spec_wrap(spec) == NOVA_SKIN_WRAP_PANEL ? "classic" : "layered"},
                  {"height", nova_skin_spec_frame_height(spec)},
                  {"minWidth", nova_skin_spec_min_width(spec)}};
    Json layers = Json::array();
    const char* modes[] = {"start", "center", "end", "repeat", "space-between", "stretch"};
    const char* sides[] = {"none", "left", "right", "top", "bottom"};
    for (int i = 0; i < nova_skin_spec_decoration_count(spec); ++i) {
        NovaSkinDecorationInfo d{};
        if (!nova_skin_spec_decoration(spec, i, &d)) throw std::runtime_error("装饰解析失败");
        layers.push_back({{"asset", nova_skin_spec_image_name(spec, d.image_index)},
            {"plane", d.layer == NOVA_SKIN_LAYER_BACKGROUND ? "background" : "foreground"},
            {"side", sides[1+d.side]}, {"avoid", sides[d.avoid]}, {"align", modes[d.mode]},
            {"width", d.width}, {"spacing", d.spacing}, {"count", d.count},
            {"x", d.x}, {"y", d.y}, {"opacity", d.opacity / 100.0}});
    }
    return {{"frame", frame}, {"layers", layers}};
}
} // namespace

// Returned UTF-8 is borrowed until the next call on this thread.
extern "C" __attribute__((visibility("default")))
const char* ns_linux_read(const char* theme, const char* skin, const char* sizes) noexcept {
    thread_local std::string json;
    try {
        Json result = {{"theme", read_theme(theme)}};
        if (skin) result["skin"] = read_skin(skin, Json::parse(sizes));
        json = result.dump();
    } catch (const std::exception& e) {
        json = Json({{"error", e.what()}}).dump(-1, ' ', false, Json::error_handler_t::replace);
    }
    return json.c_str();
}
