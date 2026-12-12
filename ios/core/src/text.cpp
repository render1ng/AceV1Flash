// text.cpp: see text.h. Each function names the Python function it follows.
#include "text.h"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <regex>

namespace acemusic {

// ---- UTF-8 --------------------------------------------------------------------------------

// Decode the code point at `i`; sets `size` to its byte length (1 for an invalid byte).
static uint32_t utf8_at(const std::string & s, size_t i, size_t * size) {
    const unsigned char c = (unsigned char) s[i];
    int                 n = c < 0x80 ? 1 : (c >> 5) == 6 ? 2 : (c >> 4) == 14 ? 3 : (c >> 3) == 30 ? 4 : 1;
    if (i + n > s.size()) {
        n = 1;
    }
    uint32_t cp = n == 1 ? c : n == 2 ? (c & 0x1f) : n == 3 ? (c & 0x0f) : (c & 0x07);
    for (int k = 1; k < n; k++) {
        cp = (cp << 6) | ((unsigned char) s[i + k] & 0x3f);
    }
    *size = (size_t) n;
    return cp;
}

std::string utf8_prefix(const std::string & text, size_t count) {
    size_t i = 0;
    for (size_t n = 0; n < count && i < text.size(); n++) {
        size_t size;
        utf8_at(text, i, &size);
        i += size;
    }
    return text.substr(0, i);
}

// Python's str.isspace() for one code point.
static bool is_space(uint32_t cp) {
    return (cp >= 0x09 && cp <= 0x0d) || (cp >= 0x1c && cp <= 0x20) || cp == 0x85 || cp == 0xa0 || cp == 0x1680 ||
           (cp >= 0x2000 && cp <= 0x200a) || cp == 0x2028 || cp == 0x2029 || cp == 0x202f || cp == 0x205f ||
           cp == 0x3000;
}

static std::string rstrip(const std::string & text) {
    size_t end = text.size();
    while (end > 0) {
        size_t start = end - 1;
        while (start > 0 && ((unsigned char) text[start] & 0xc0) == 0x80) {
            start--;
        }
        size_t size;
        if (!is_space(utf8_at(text, start, &size))) {
            break;
        }
        end = start;
    }
    return text.substr(0, end);
}

std::string strip(const std::string & text) {
    size_t begin = 0;
    while (begin < text.size()) {
        size_t size;
        if (!is_space(utf8_at(text, begin, &size))) {
            break;
        }
        begin += size;
    }
    return rstrip(text.substr(begin));
}

// Python's str.splitlines() (no keepends).
static std::vector<std::string> splitlines(const std::string & text) {
    std::vector<std::string> lines;
    std::string              line;
    size_t                   i = 0;
    bool                     pending = false;
    while (i < text.size()) {
        size_t   size;
        uint32_t cp    = utf8_at(text, i, &size);
        bool     brk   = cp == '\n' || cp == '\r' || cp == 0x0b || cp == 0x0c || cp == 0x1c || cp == 0x1d ||
                   cp == 0x1e || cp == 0x85 || cp == 0x2028 || cp == 0x2029;
        if (brk) {
            if (cp == '\r' && i + 1 < text.size() && text[i + 1] == '\n') {
                size = 2;
            }
            lines.push_back(line);
            line.clear();
            pending = false;
        } else {
            line.append(text, i, size);
            pending = true;
        }
        i += size;
    }
    if (pending) {
        lines.push_back(line);
    }
    return lines;
}

static std::string replace_all(std::string text, const std::string & from, const std::string & to) {
    for (size_t at = 0; (at = text.find(from, at)) != std::string::npos; at += to.size()) {
        text.replace(at, from.size(), to);
    }
    return text;
}

static bool starts_with(const std::string & text, const std::string & prefix) {
    return text.compare(0, prefix.size(), prefix) == 0;
}

// ---- contract.py ------------------------------------------------------------------------

static const char * SYSTEM_PROMPT = "# Instruction\nGenerate audio semantic tokens based on the given conditions:\n\n";

bool is_instrumental_lyric(const std::string & value) {
    static const std::regex star(R"(\[\s*\*\s*\])");
    static const std::regex tags(R"((?:\[\d{1,2}:\d{2}\]\s*)*(?:\[[^\]]+\]\s*)+)");
    if (strip(value).empty()) {
        return true;
    }
    for (const auto & line : splitlines(value)) {
        const std::string stripped = strip(line);
        if (stripped.empty() || std::regex_match(stripped, star) || std::regex_match(stripped, tags)) {
            continue;
        }
        return false;
    }
    return true;
}

std::string prepare_user_prompt(const std::string & caption_in, const std::string & lyrics) {
    const std::string caption = strip(caption_in);
    if (caption.empty()) {
        throw std::invalid_argument("LM caption cannot be empty");
    }
    std::string normalized = replace_all(replace_all(lyrics, "\r\n", "\n"), "\r", "\n");
    std::string joined;
    const auto  lines = splitlines(normalized);
    for (size_t i = 0; i < lines.size(); i++) {
        joined += (i ? "\n" : "") + strip(lines[i]);
    }
    if (is_instrumental_lyric(joined)) {
        joined = "[Instrumental]";
    }
    return utf8_prefix("# Caption\n" + caption + "\n\n# Lyric\n" + joined + "\n", 4096);
}

std::string build_chat_prompt(const std::string & user_prompt) {
    return "<|im_start|>system\n" + rstrip(SYSTEM_PROMPT) + "<|im_end|>\n<|im_start|>user\n" + user_prompt +
           "<|im_end|>\n<|im_start|>assistant\n";
}

int code_generation_budget(double duration_seconds, int configured_max) {
    if (!std::isfinite(duration_seconds) || !(duration_seconds > 0 && duration_seconds <= MAX_DURATION_SECONDS)) {
        throw std::invalid_argument("duration_seconds must be finite and in (0, 600]");
    }
    const int budget = (int) std::floor(duration_seconds * MUSIC_TOKEN_RATE_HZ);
    if (budget < 2) {
        throw std::invalid_argument("duration_seconds must allow at least one music-token pair");
    }
    if (budget > configured_max) {
        throw std::invalid_argument("duration requires more music tokens than allowed");
    }
    return budget;
}

long long cot_retry_seed(long long seed, int attempt) {
    return seed + (long long) attempt * COT_RETRY_SEED_STRIDE;
}

std::string format_g15(double value) {
    char buffer[64];
    snprintf(buffer, sizeof(buffer), "%.15g", value);
    return buffer;
}

// Python's repr() of a float.
std::string python_float(double value) {
    if (std::isnan(value)) {
        return "nan";
    }
    if (std::isinf(value)) {
        return value > 0 ? "inf" : "-inf";
    }
    char buffer[64];
    int  precision = 1;
    for (; precision <= 17; precision++) {
        snprintf(buffer, sizeof(buffer), "%.*e", precision - 1, value);
        if (std::strtod(buffer, nullptr) == value) {
            break;
        }
    }
    // buffer: [-]d.ddde[+-]XX
    std::string text(buffer), sign;
    if (text[0] == '-') {
        sign = "-";
        text = text.substr(1);
    }
    const size_t e        = text.find('e');
    const int    exponent = atoi(text.c_str() + e + 1);
    std::string  digits   = text.substr(0, 1) + (e > 2 ? text.substr(2, e - 2) : "");
    while (digits.size() > 1 && digits.back() == '0') {
        digits.pop_back();
    }
    if (exponent >= -4 && exponent < 16) {
        std::string out;
        if (exponent < 0) {
            out = "0." + std::string((size_t) (-exponent - 1), '0') + digits;
        } else if ((int) digits.size() <= exponent + 1) {
            out = digits + std::string((size_t) (exponent + 1 - (int) digits.size()), '0') + ".0";
        } else {
            out = digits.substr(0, exponent + 1) + "." + digits.substr(exponent + 1);
        }
        return sign + out;
    }
    std::string mantissa = digits.size() > 1 ? digits.substr(0, 1) + "." + digits.substr(1) : digits;
    snprintf(buffer, sizeof(buffer), "e%c%02d", exponent < 0 ? '-' : '+', std::abs(exponent));
    return sign + mantissa + buffer;
}

// PyYAML's implicit resolver (YAML 1.1) for a plain scalar.
static YamlValue resolve_plain(const std::string & text) {
    static const std::regex null_re(R"(~|null|Null|NULL|)");
    static const std::regex bool_re(R"(yes|Yes|YES|no|No|NO|true|True|TRUE|false|False|FALSE|on|On|ON|off|Off|OFF)");
    static const std::regex int_re(
        R"([-+]?0b[0-1_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+|[-+]?[1-9][0-9_]*(?::[0-5]?[0-9])+)");
    static const std::regex float_re(
        R"([-+]?(?:[0-9][0-9_]*)\.[0-9_]*(?:[eE][-+][0-9]+)?|\.[0-9_]+(?:[eE][-+][0-9]+)?|[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))");
    YamlValue v;
    if (std::regex_match(text, null_re)) {
        v.kind = YamlValue::Null;
        v.text = "None";
        return v;
    }
    if (std::regex_match(text, bool_re)) {
        const char c = (char) tolower(text[0]);
        const bool on = c == 'y' || c == 't' || (c == 'o' && tolower(text[1]) == 'n');
        v.kind        = YamlValue::Bool;
        v.text        = on ? "True" : "False";
        v.number      = on;
        return v;
    }
    std::string clean;
    for (char c : text) {
        if (c != '_') {
            clean += c;
        }
    }
    auto sexagesimal = [](std::string digits) {
        double sign = 1;
        if (digits[0] == '-' || digits[0] == '+') {
            sign   = digits[0] == '-' ? -1 : 1;
            digits = digits.substr(1);
        }
        double value = 0;
        size_t start = 0;
        while (true) {
            size_t colon = digits.find(':', start);
            value        = value * 60 + std::strtod(digits.substr(start, colon - start).c_str(), nullptr);
            if (colon == std::string::npos) {
                break;
            }
            start = colon + 1;
        }
        return sign * value;
    };
    if (std::regex_match(text, int_re)) {
        v.kind = YamlValue::Int;
        long long value;
        std::string body = clean;
        int         sign = 1;
        if (body[0] == '-' || body[0] == '+') {
            sign = body[0] == '-' ? -1 : 1;
            body = body.substr(1);
        }
        if (body.find(':') != std::string::npos) {
            value = (long long) sexagesimal(body);
        } else if (starts_with(body, "0b")) {
            value = std::strtoll(body.c_str() + 2, nullptr, 2);
        } else if (starts_with(body, "0x")) {
            value = std::strtoll(body.c_str() + 2, nullptr, 16);
        } else if (body.size() > 1 && body[0] == '0') {
            value = std::strtoll(body.c_str(), nullptr, 8);
        } else {
            value = std::strtoll(body.c_str(), nullptr, 10);
        }
        value *= sign;
        v.number = (double) value;
        v.text   = std::to_string(value);
        return v;
    }
    if (std::regex_match(text, float_re)) {
        v.kind = YamlValue::Float;
        std::string lower = clean;
        std::transform(lower.begin(), lower.end(), lower.begin(), ::tolower);
        if (lower.find(".inf") != std::string::npos) {
            v.number = lower[0] == '-' ? -INFINITY : INFINITY;
        } else if (lower.find(".nan") != std::string::npos) {
            v.number = NAN;
        } else if (clean.find(':') != std::string::npos) {
            v.number = sexagesimal(clean);
        } else {
            v.number = std::strtod(clean.c_str(), nullptr);
        }
        v.text = python_float(v.number);
        return v;
    }
    v.kind = YamlValue::String;
    v.text = text;
    return v;
}

const PlanYaml::Field * PlanYaml::find(const std::string & key) const {
    for (auto it = fields.rbegin(); it != fields.rend(); ++it) {
        if (it->key == key) {
            return &*it;
        }
    }
    return nullptr;
}

namespace {

struct Line {
    size_t      start, end;  // byte span without the newline
    std::string text;
};

bool blank(const std::string & line) {
    return line.find_first_not_of(" \t") == std::string::npos;
}

// The value of a double-quoted scalar from `text` at the opening quote; sets `end` past the
// closing quote. Line breaks inside fold to one space (blank lines to newlines).
std::string double_quoted(const std::string & text, size_t open, size_t * end) {
    std::string out;
    size_t      i = open + 1;
    while (i < text.size()) {
        const char c = text[i];
        if (c == '"') {
            *end = i + 1;
            return out;
        }
        if (c == '\\' && i + 1 < text.size()) {
            const char e = text[i + 1];
            switch (e) {
                case 'n': out += '\n'; break;
                case 't': out += '\t'; break;
                case '"': out += '"'; break;
                case '\\': out += '\\'; break;
                case '/': out += '/'; break;
                case '0': out += '\0'; break;
                case ' ': out += ' '; break;
                case '\n': break;  // escaped line break: joined without a space
                default: out += e; break;
            }
            i += 2;
            continue;
        }
        if (c == '\n') {
            while (!out.empty() && (out.back() == ' ' || out.back() == '\t')) {
                out.pop_back();
            }
            size_t j      = i + 1;
            int    breaks = 0;
            while (j < text.size()) {
                size_t k = j;
                while (k < text.size() && (text[k] == ' ' || text[k] == '\t')) {
                    k++;
                }
                if (k < text.size() && text[k] == '\n') {
                    breaks++;
                    j = k + 1;
                } else {
                    j = k;
                    break;
                }
            }
            out += breaks ? std::string((size_t) breaks, '\n') : " ";
            i = j;
            continue;
        }
        out += c;
        i++;
    }
    throw PlanError("CoT is not valid YAML: unterminated double-quoted scalar");
}

std::string single_quoted(const std::string & text, size_t open, size_t * end) {
    std::string out;
    size_t      i = open + 1;
    while (i < text.size()) {
        const char c = text[i];
        if (c == '\'') {
            if (i + 1 < text.size() && text[i + 1] == '\'') {
                out += '\'';
                i += 2;
                continue;
            }
            *end = i + 1;
            return out;
        }
        if (c == '\n') {
            while (!out.empty() && (out.back() == ' ' || out.back() == '\t')) {
                out.pop_back();
            }
            size_t j      = i + 1;
            int    breaks = 0;
            while (j < text.size()) {
                size_t k = j;
                while (k < text.size() && (text[k] == ' ' || text[k] == '\t')) {
                    k++;
                }
                if (k < text.size() && text[k] == '\n') {
                    breaks++;
                    j = k + 1;
                } else {
                    j = k;
                    break;
                }
            }
            out += breaks ? std::string((size_t) breaks, '\n') : " ";
            i = j;
            continue;
        }
        out += c;
        i++;
    }
    throw PlanError("CoT is not valid YAML: unterminated single-quoted scalar");
}

// Strip a plain scalar's trailing comment and check it holds no mapping indicator.
std::string plain_piece(const std::string & raw) {
    std::string piece = raw;
    for (size_t i = 0; i < piece.size(); i++) {
        if (piece[i] == '#' && i > 0 && (piece[i - 1] == ' ' || piece[i - 1] == '\t')) {
            piece = piece.substr(0, i);
            break;
        }
    }
    while (!piece.empty() && (piece.back() == ' ' || piece.back() == '\t')) {
        piece.pop_back();
    }
    size_t begin = piece.find_first_not_of(" \t");
    piece        = begin == std::string::npos ? "" : piece.substr(begin);
    if (piece.find(": ") != std::string::npos || piece.find(":\t") != std::string::npos ||
        (!piece.empty() && piece.back() == ':')) {
        throw PlanError("CoT is not valid YAML: mapping values are not allowed here");
    }
    return piece;
}

}  // namespace

PlanYaml parse_yaml_mapping(const std::string & body) {
    std::vector<Line> lines;
    for (size_t start = 0; start <= body.size();) {
        size_t nl = body.find('\n', start);
        size_t end = nl == std::string::npos ? body.size() : nl;
        lines.push_back({ start, end, body.substr(start, end - start) });
        if (nl == std::string::npos) {
            break;
        }
        start = nl + 1;
    }
    PlanYaml out;
    size_t   i = 0;
    auto is_comment = [](const std::string & line) {
        size_t k = line.find_first_not_of(" \t");
        return k != std::string::npos && line[k] == '#';
    };
    while (i < lines.size()) {
        const std::string & line = lines[i].text;
        if (blank(line) || is_comment(line) || line == "---") {
            i++;
            continue;
        }
        if (line[0] == ' ' || line[0] == '\t') {
            throw PlanError("CoT is not valid YAML: unexpected indentation");
        }
        // key: the text before the first ':' followed by a space or the end of the line
        size_t colon = std::string::npos;
        for (size_t k = 0; k < line.size(); k++) {
            if (line[k] == ':' && (k + 1 == line.size() || line[k + 1] == ' ' || line[k + 1] == '\t')) {
                colon = k;
                break;
            }
        }
        if (colon == std::string::npos || colon == 0) {
            throw PlanError("CoT YAML must be a mapping");
        }
        PlanYaml::Field field;
        field.key = strip(line.substr(0, colon));
        if (field.key.size() >= 2 && (field.key[0] == '"' || field.key[0] == '\'') && field.key.back() == field.key[0]) {
            field.key = field.key.substr(1, field.key.size() - 2);
        }
        size_t vstart = colon + 1;
        while (vstart < line.size() && (line[vstart] == ' ' || line[vstart] == '\t')) {
            vstart++;
        }
        // The continuation lines: indented or blank lines before the next key.
        size_t last = i;
        for (size_t j = i + 1; j < lines.size(); j++) {
            const std::string & next = lines[j].text;
            if (blank(next)) {
                continue;
            }
            if (next[0] == ' ' || next[0] == '\t') {
                last = j;
                continue;
            }
            break;
        }
        const size_t value_abs = lines[i].start + vstart;
        const char   first     = vstart < line.size() ? line[vstart] : '\0';
        if (first == '"' || first == '\'') {
            size_t      end;
            std::string text = first == '"' ? double_quoted(body, value_abs, &end) : single_quoted(body, value_abs, &end);
            // only spaces or a comment may follow the closing quote on its line
            size_t      eol  = body.find('\n', end);
            std::string rest = body.substr(end, (eol == std::string::npos ? body.size() : eol) - end);
            size_t      k    = rest.find_first_not_of(" \t");
            if (k != std::string::npos && rest[k] != '#') {
                throw PlanError("CoT is not valid YAML: text after a quoted scalar");
            }
            field.value.kind = YamlValue::String;
            field.value.text = text;
            field.value_start = value_abs;
            field.value_end   = end;
            while (i < lines.size() && lines[i].end < end) {
                i++;
            }
            i++;
            // indented lines after the closing quote are an error in YAML
            if (i < lines.size() && !blank(lines[i].text) && (lines[i].text[0] == ' ' || lines[i].text[0] == '\t') &&
                !is_comment(lines[i].text)) {
                throw PlanError("CoT is not valid YAML: indentation after a quoted scalar");
            }
            out.fields.push_back(field);
            continue;
        }
        if (first == '|' || first == '>') {
            // A block scalar: the indented lines, kept (|) or folded (>), one final newline.
            std::vector<std::string> block;
            size_t                   indent = std::string::npos;
            for (size_t j = i + 1; j <= last; j++) {
                const std::string & next = lines[j].text;
                if (!blank(next)) {
                    indent = std::min(indent, next.find_first_not_of(" \t"));
                }
            }
            for (size_t j = i + 1; j <= last; j++) {
                const std::string & next = lines[j].text;
                block.push_back(blank(next) ? "" : next.substr(std::min(indent, next.size())));
            }
            while (!block.empty() && block.back().empty()) {
                block.pop_back();
            }
            std::string text;
            for (size_t j = 0; j < block.size(); j++) {
                if (j) {
                    text += first == '|' || block[j].empty() || block[j - 1].empty() ? "\n" : " ";
                }
                text += block[j];
            }
            if (!block.empty() && line.find('-', vstart) == std::string::npos) {
                text += "\n";
            }
            field.value.kind  = YamlValue::String;
            field.value.text  = text;
            field.value_start = value_abs;
            field.value_end   = lines[last].end;
            out.fields.push_back(field);
            i = last + 1;
            continue;
        }
        if (first == '[' || first == '{' || (first == '\0' && last > i)) {
            // A flow or nested collection: no plan field is one, so it is not used.
            const std::string & next = last > i ? lines[i + 1].text : line;
            (void) next;
            field.value.kind  = YamlValue::Null;
            field.value.text  = "None";
            field.value_start = value_abs;
            field.value_end   = lines[last].end;
            if (first == '\0') {
                // An indented continuation under an empty value: a nested block (list or map).
                size_t k = std::string::npos;
                for (size_t j = i + 1; j <= last && k == std::string::npos; j++) {
                    if (!blank(lines[j].text)) {
                        k = j;
                    }
                }
                const std::string & nested = lines[k].text;
                const std::string   inner  = strip(nested);
                const bool          list   = starts_with(inner, "- ") || inner == "-";
                bool                map    = false;
                for (size_t p = 0; p + 1 <= inner.size(); p++) {
                    if (inner[p] == ':' && (p + 1 == inner.size() || inner[p + 1] == ' ')) {
                        map = true;
                        break;
                    }
                }
                if (!list && !map) {
                    // A plain scalar written on the next lines.
                    std::string text;
                    int         breaks = 0;
                    for (size_t j = i + 1; j <= last; j++) {
                        if (blank(lines[j].text)) {
                            breaks++;
                            continue;
                        }
                        std::string piece = plain_piece(lines[j].text);
                        if (!text.empty()) {
                            text += breaks ? std::string((size_t) breaks, '\n') : " ";
                        }
                        breaks = 0;
                        text += piece;
                        field.value_start = field.value_start == value_abs ? lines[j].start + lines[j].text.find_first_not_of(" \t") : field.value_start;
                        field.value_end = lines[j].start + lines[j].text.find_last_not_of(" \t") + 1;
                    }
                    field.value = resolve_plain(text);
                }
            }
            out.fields.push_back(field);
            i = last + 1;
            continue;
        }
        // A plain scalar, folded over its continuation lines.
        std::string text   = plain_piece(line.substr(vstart));
        size_t      vend   = lines[i].start + vstart + text.size();
        int         breaks = 0;
        for (size_t j = i + 1; j <= last; j++) {
            if (blank(lines[j].text)) {
                breaks++;
                continue;
            }
            if (is_comment(lines[j].text)) {
                break;
            }
            std::string piece = plain_piece(lines[j].text);
            text += breaks ? std::string((size_t) breaks, '\n') : " ";
            breaks = 0;
            text += piece;
            const size_t lead = lines[j].text.find_first_not_of(" \t");
            vend              = lines[j].start + lead + piece.size();
        }
        if (!text.empty() && (text[0] == '@' || text[0] == '`')) {
            throw PlanError("CoT is not valid YAML: reserved indicator");
        }
        field.value       = resolve_plain(text);
        field.value_start = value_abs;
        field.value_end   = text.empty() ? value_abs : vend;
        out.fields.push_back(field);
        i = last + 1;
    }
    if (out.fields.empty()) {
        throw PlanError("CoT YAML must be a mapping, got NoneType");
    }
    return out;
}

static std::optional<std::string> usable_caption(const YamlValue & value) {
    if (value.kind != YamlValue::String) {
        return std::nullopt;
    }
    std::string text  = strip(value.text);
    std::string lower = text;
    std::transform(lower.begin(), lower.end(), lower.begin(), ::tolower);
    if (text.empty() || lower == "n/a" || lower == "none" || lower == "null") {
        return std::nullopt;
    }
    return text;
}

PlanMeta parse_cot_metadata(const std::string & cot_text) {
    const std::string body   = strip(replace_all(replace_all(cot_text, "<think>", ""), "</think>", ""));
    const PlanYaml    parsed = parse_yaml_mapping(body);
    PlanMeta          result;
    for (const char * key : { "caption", "bpm", "keyscale", "timesignature", "duration", "language" }) {
        const PlanYaml::Field * field = parsed.find(key);
        if (!field) {
            continue;
        }
        YamlValue value = field->value;
        if (std::string(key) == "caption") {
            auto caption = usable_caption(value);
            if (!caption) {
                continue;
            }
            value.text = *caption;
        }
        if (value.kind == YamlValue::Null || (value.kind == YamlValue::String && (value.text.empty() || value.text == "N/A"))) {
            continue;
        }
        if (std::string(key) == "timesignature") {
            value.kind = YamlValue::String;
        }
        result[key] = value;
    }
    return result;
}

std::pair<std::string, bool> extract_cot(const std::string & text) {
    const size_t at = text.find("</think>");
    if (at == std::string::npos) {
        return { text, false };
    }
    return { text.substr(0, at) + "</think>", true };
}

double inferred_duration_seconds(const PlanMeta & meta) {
    auto it = meta.find("duration");
    if (it == meta.end() || it->second.kind == YamlValue::Null || it->second.kind == YamlValue::Bool) {
        throw PlanError("CoT duration must be a finite number");
    }
    double value;
    if (it->second.is_number()) {
        value = it->second.number;
    } else {
        // Python's float() of a string
        const std::string text = strip(it->second.text);
        char *            end  = nullptr;
        value                  = std::strtod(text.c_str(), &end);
        if (text.empty() || *end != '\0') {
            throw PlanError("CoT duration must be a finite number");
        }
    }
    if (!std::isfinite(value)) {
        throw PlanError("CoT duration must be a finite number");
    }
    return value;
}

double automatic_duration(const PlanMeta & meta) {
    const double duration = inferred_duration_seconds(meta);
    const double ceiling  = std::min(MAX_DURATION_SECONDS, (double) MAX_CODE_NEW_TOKENS / MUSIC_TOKEN_RATE_HZ);
    return std::max(MIN_AUTOMATIC_DURATION_SECONDS, std::min(duration, ceiling));
}

std::string replace_cot_field(const std::string & cot_text, const std::string & key, const std::string & value) {
    const size_t open = cot_text.find("<think>");
    if (open == std::string::npos) {
        throw std::invalid_argument("substring not found");
    }
    const size_t start = open + 7;
    const size_t end   = cot_text.find("</think>", start);
    if (end == std::string::npos) {
        throw std::invalid_argument("substring not found");
    }
    const std::string body   = cot_text.substr(start, end - start);
    PlanYaml          parsed;
    try {
        parsed = parse_yaml_mapping(body);
    } catch (const PlanError &) {
        throw PlanError("CoT YAML must be a mapping");
    }
    int count = 0;
    for (auto & f : parsed.fields) {
        count += f.key == key;
    }
    if (count > 1) {
        throw PlanError("CoT YAML has duplicate " + key + " fields");
    }
    if (const PlanYaml::Field * field = parsed.find(key)) {
        return cot_text.substr(0, start + field->value_start) + value + cot_text.substr(start + field->value_end);
    }
    return rstrip(cot_text.substr(0, end)) + "\n" + key + ": " + value + "\n" + cot_text.substr(end);
}

std::string replace_cot_duration(const std::string & cot_text, double duration_seconds) {
    code_generation_budget(duration_seconds);
    return replace_cot_field(cot_text, "duration", format_g15(duration_seconds));
}

// ---- stages.py ----------------------------------------------------------------------------

std::string completed_abc_prefix(const std::string & text) {
    // header: the first line that starts with "K:" and ends with a newline
    size_t header_end = std::string::npos;
    for (size_t line = 0; line < text.size();) {
        size_t nl = text.find('\n', line);
        if (nl == std::string::npos) {
            break;
        }
        if (text.compare(line, 2, "K:") == 0) {
            header_end = nl + 1;
            break;
        }
        line = nl + 1;
    }
    if (header_end == std::string::npos) {
        return "";
    }
    std::string notation = text.substr(header_end);
    // Blank out comments, header lines and quoted chord names, which can contain bars:
    //   ^\s*(?:%|[A-Za-z]:).*?$ | "[^"\n]*" | %[^\n]*      (re.M)
    auto ws = [](char c) {
        return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v';
    };
    for (size_t pos = 0; pos < notation.size();) {
        size_t end = std::string::npos;
        if (pos == 0 || notation[pos - 1] == '\n') {
            size_t k = pos;
            while (k < notation.size() && ws(notation[k])) {
                k++;
            }
            if (k < notation.size() &&
                (notation[k] == '%' || (isalpha((unsigned char) notation[k]) && k + 1 < notation.size() && notation[k + 1] == ':'))) {
                size_t nl = notation.find('\n', k);
                end       = nl == std::string::npos ? notation.size() : nl;
            }
        }
        if (end == std::string::npos && notation[pos] == '"') {
            size_t k = pos + 1;
            while (k < notation.size() && notation[k] != '"' && notation[k] != '\n') {
                k++;
            }
            if (k < notation.size() && notation[k] == '"') {
                end = k + 1;
            }
        }
        if (end == std::string::npos && notation[pos] == '%') {
            size_t nl = notation.find('\n', pos);
            end       = nl == std::string::npos ? notation.size() : nl;
        }
        if (end == std::string::npos) {
            pos++;
            continue;
        }
        std::fill(notation.begin() + pos, notation.begin() + end, ' ');
        pos = end;
    }
    // the last bar line: \|(?:\||\]|:)? | :\|
    size_t boundary = std::string::npos;
    for (size_t pos = 0; pos < notation.size();) {
        if (notation[pos] == '|') {
            size_t end = pos + 1;
            if (end < notation.size() && (notation[end] == '|' || notation[end] == ']' || notation[end] == ':')) {
                end++;
            }
            boundary = end;
            pos      = end;
        } else if (notation[pos] == ':' && pos + 1 < notation.size() && notation[pos + 1] == '|') {
            boundary = pos + 2;
            pos += 2;
        } else {
            pos++;
        }
    }
    if (boundary == std::string::npos) {
        return "";
    }
    bool note = false;
    for (size_t k = 0; k < boundary; k++) {
        const char c = notation[k];
        if ((c >= 'A' && c <= 'G') || (c >= 'a' && c <= 'g') || c == 'z' || c == 'Z') {
            note = true;
            break;
        }
    }
    return note ? text.substr(0, header_end + boundary) : "";
}

static const char * const PLAN_FIELDS[] = { "bpm", "caption", "duration", "keyscale", "language", "timesignature" };

static int plan_field_index(const std::string & key) {
    for (int i = 0; i < 6; i++) {
        if (key == PLAN_FIELDS[i]) {
            return i;
        }
    }
    return -1;
}

std::optional<std::string> given_plan_prefix(const std::string & text, const std::map<std::string, std::string> & given) {
    struct Written {
        size_t      start;
        std::string key, value;
    };
    // (?m)^([a-z_]+):(.*)$
    std::vector<Written> fields;
    for (size_t line = 0; line <= text.size();) {
        size_t      nl   = text.find('\n', line);
        std::string body = text.substr(line, (nl == std::string::npos ? text.size() : nl) - line);
        size_t      k    = 0;
        while (k < body.size() && ((body[k] >= 'a' && body[k] <= 'z') || body[k] == '_')) {
            k++;
        }
        if (k > 0 && k < body.size() && body[k] == ':') {
            fields.push_back({ line, body.substr(0, k), strip(body.substr(k + 1)) });
        }
        if (nl == std::string::npos) {
            break;
        }
        line = nl + 1;
    }
    for (const char * key : PLAN_FIELDS) {
        auto it = given.find(key);
        if (it == given.end()) {
            continue;
        }
        const Written * written = nullptr;
        for (auto & f : fields) {
            if (f.key == key) {
                written = &f;
                break;
            }
        }
        if (written && written->value == it->second) {
            continue;
        }
        size_t cut;
        if (written) {
            cut = written->start;
        } else {
            cut = std::string::npos;
            for (auto & f : fields) {
                const int index = plan_field_index(f.key);
                if (index >= 0 && index > plan_field_index(key)) {
                    cut = std::min(cut, f.start);
                }
            }
            if (cut == std::string::npos) {
                cut = text.find("</think>");
                if (cut == std::string::npos) {
                    throw std::invalid_argument("substring not found");
                }
            }
        }
        return text.substr(0, cut) + key + ": " + it->second + "\n";
    }
    return std::nullopt;
}

PlanMeta completed_metadata(const std::string & text_in) {
    const std::string text = starts_with(text_in, "<think>") ? text_in.substr(7) : text_in;
    // (?m)^[a-z][a-z_]*:\s*
    std::vector<size_t> starts;
    for (size_t line = 0; line < text.size();) {
        size_t k = line;
        if (text[k] >= 'a' && text[k] <= 'z') {
            k++;
            while (k < text.size() && ((text[k] >= 'a' && text[k] <= 'z') || text[k] == '_')) {
                k++;
            }
            if (k < text.size() && text[k] == ':') {
                starts.push_back(line);
            }
        }
        size_t nl = text.find('\n', line);
        if (nl == std::string::npos) {
            break;
        }
        line = nl + 1;
    }
    if (starts.size() < 2) {
        return {};
    }
    try {
        return parse_cot_metadata(text.substr(0, starts.back()));
    } catch (const std::exception &) {
        return {};
    }
}

// ---- options.py ---------------------------------------------------------------------------

std::map<std::string, std::string> score_metas(const std::string & abc) {
    static const std::regex key_re(R"(K:\s*([A-G])([#b]?)(m|min|minor|maj|major)?\s*)");
    static const std::regex metre_re(R"(M:\s*(\d+)/(\d+)\s*)");
    static const std::regex tempo_re(R"(Q:\s*(\d+)/(\d+)\s*=\s*(\d+(?:\.\d+)?)\s*)");
    std::map<std::string, std::string> metas;
    bool                               key = false, metre = false, tempo = false;
    for (const auto & raw : splitlines(abc)) {
        std::smatch m;
        if (!key && std::regex_match(raw, m, key_re)) {
            key                 = true;
            const std::string q = m[3];
            const bool minor    = q == "m" || q == "min" || q == "minor";
            metas["keyscale"]   = m[1].str() + (m[2] == "b" ? "\u266d" : m[2].str()) + (minor ? " minor" : " major");
        } else if (!metre && std::regex_match(raw, m, metre_re)) {
            metre                  = true;
            metas["timesignature"] = m[1];
        } else if (!tempo && std::regex_match(raw, m, tempo_re)) {
            tempo            = true;
            const double bpm = std::strtod(m[3].str().c_str(), nullptr) * 4 * std::stoi(m[1]) / std::stoi(m[2]);
            if (bpm == std::floor(bpm)) {
                metas["bpm"] = std::to_string((long long) bpm);
            } else {
                metas["bpm"] = python_float(std::round(bpm * 10) / 10);
            }
        }
    }
    return metas;
}

// ---- conditions.py ------------------------------------------------------------------------

const char * const TRAINING_LANGUAGES[] = { "en", "es", "pt", "ja", "fr", "ru", "ko", "de", "it", "tr",
                                            "id", "pl", "th", "hi", "sv", "vi", "ar", "he", "nl", "zh",
                                            "nb", "uk", "el", "tl", "fi", "hu", "cs", "hr", "da", "ca",
                                            "ro", "ms", "fa", "sr", "pa", "bn", "af", "ta", "az", "sk",
                                            "sw", "zu", "lv", "te", "bg", "lt", "kk", "is", "ur", "la" };
const int          TRAINING_LANGUAGE_COUNT = (int) (sizeof(TRAINING_LANGUAGES) / sizeof(TRAINING_LANGUAGES[0]));

std::string detect_language_by_script(const std::string & words) {
    // Counts by script; Latin text falls through to a small function-word vote.
    std::map<std::string, int> scripts;
    bool                       ukrainian = false, persian = false, urdu = false, vietnamese = false;
    for (size_t i = 0; i < words.size();) {
        size_t   size;
        uint32_t cp = utf8_at(words, i, &size);
        i += size;
        if ((cp >= 0xac00 && cp <= 0xd7af) || (cp >= 0x1100 && cp <= 0x11ff) || (cp >= 0x3130 && cp <= 0x318f)) {
            scripts["ko"]++;
        } else if (cp >= 0x3040 && cp <= 0x30ff) {
            scripts["kana"]++;
        } else if (cp >= 0x4e00 && cp <= 0x9fff) {
            scripts["han"]++;
        } else if (cp >= 0x0400 && cp <= 0x04ff) {
            scripts["cyrillic"]++;
            ukrainian |= cp == 0x0456 || cp == 0x0457 || cp == 0x0454 || cp == 0x0491;
        } else if (cp >= 0x0600 && cp <= 0x06ff) {
            scripts["ar"]++;
            persian |= cp == 0x067e || cp == 0x0686 || cp == 0x0698 || cp == 0x06af;
            urdu |= cp == 0x0679 || cp == 0x0688 || cp == 0x0691 || cp == 0x06ba || cp == 0x06d2;
        } else if (cp >= 0x0590 && cp <= 0x05ff) {
            scripts["he"]++;
        } else if (cp >= 0x0e00 && cp <= 0x0e7f) {
            scripts["th"]++;
        } else if (cp >= 0x0900 && cp <= 0x097f) {
            scripts["hi"]++;
        } else if (cp >= 0x0980 && cp <= 0x09ff) {
            scripts["bn"]++;
        } else if (cp >= 0x0a00 && cp <= 0x0a7f) {
            scripts["pa"]++;
        } else if (cp >= 0x0b80 && cp <= 0x0bff) {
            scripts["ta"]++;
        } else if (cp >= 0x0c00 && cp <= 0x0c7f) {
            scripts["te"]++;
        } else if (cp >= 0x0370 && cp <= 0x03ff) {
            scripts["el"]++;
        } else if ((cp >= 'a' && cp <= 'z') || (cp >= 'A' && cp <= 'Z') || (cp >= 0xc0 && cp <= 0x24f) ||
                   (cp >= 0x1e00 && cp <= 0x1eff)) {
            scripts["latin"]++;
            vietnamese |= (cp >= 0x1ea0 && cp <= 0x1ef9) || cp == 0x01a1 || cp == 0x01b0 || cp == 0x0111;
        }
    }
    std::string best;
    int         count = 0;
    for (auto & [name, n] : scripts) {
        if (n > count) {
            best  = name;
            count = n;
        }
    }
    if (best.empty()) {
        return "en";
    }
    if (best == "kana" || (best == "han" && scripts["kana"] > 0)) {
        return "ja";
    }
    if (best == "han") {
        return "zh";
    }
    if (best == "cyrillic") {
        return ukrainian ? "uk" : "ru";
    }
    if (best == "ar") {
        return urdu ? "ur" : persian ? "fa" : "ar";
    }
    if (best != "latin") {
        return best;
    }
    if (vietnamese) {
        return "vi";
    }
    static const std::map<std::string, std::vector<std::string>> function_words = {
        { "en", { "the", "and", "you", "i", "my", "is", "to", "of", "in", "me", "it", "your", "we", "love" } },
        { "es", { "el", "la", "que", "de", "y", "en", "mi", "tu", "yo", "los", "por", "con", "amor", "es" } },
        { "pt", { "o", "a", "que", "de", "e", "eu", "meu", "não", "você", "com", "um", "uma", "amor", "é" } },
        { "fr", { "le", "la", "et", "je", "tu", "de", "les", "des", "est", "mon", "pas", "dans", "amour", "que" } },
        { "de", { "der", "die", "und", "ich", "du", "das", "nicht", "ist", "mein", "mit", "ein", "eine", "liebe" } },
        { "it", { "il", "la", "che", "di", "e", "io", "tu", "non", "mi", "un", "una", "amore", "sono", "per" } },
        { "nl", { "de", "het", "een", "en", "ik", "je", "niet", "van", "mijn", "is", "dat", "liefde" } },
        { "pl", { "i", "w", "nie", "się", "na", "jest", "to", "że", "mnie", "ty", "ja", "miłość" } },
        { "tr", { "bir", "ve", "ben", "sen", "bu", "çok", "ne", "için", "aşk", "gibi", "da", "de" } },
        { "id", { "yang", "dan", "aku", "kau", "di", "ini", "itu", "tak", "cinta", "kita", "dengan", "akan" } },
        { "sv", { "och", "jag", "du", "att", "det", "en", "är", "inte", "min", "på", "kärlek", "som" } },
    };
    std::map<std::string, int> votes;
    std::string                word;
    auto                       flush = [&] {
        if (!word.empty()) {
            for (auto & [language, list] : function_words) {
                votes[language] += std::count(list.begin(), list.end(), word) > 0;
            }
        }
        word.clear();
    };
    for (size_t i = 0; i < words.size();) {
        size_t   size;
        uint32_t cp = utf8_at(words, i, &size);
        if (cp < 0x80 && !isalpha((int) cp)) {
            flush();
        } else {
            word += cp < 0x80 ? (char) tolower((int) cp) : 0;
            if (cp >= 0x80) {
                word.pop_back();
                word.append(words, i, size);
            }
        }
        i += size;
    }
    flush();
    std::string language = "en";
    int         most     = 0;
    for (auto & [name, n] : votes) {
        if (n > most || (n == most && name == "en")) {
            language = name;
            most     = n;
        }
    }
    return language;
}

std::string dit_language(const YamlValue & planned, const std::string & lyrics, const LanguageDetector & detect) {
    static const std::regex tag(R"(\[[^\]]*\])");
    const std::string       words = strip(std::regex_replace(lyrics, tag, " "));
    if (words.empty()) {
        return "zxx";
    }
    // str(planned or "")
    const bool        falsy = planned.kind == YamlValue::Null || (planned.is_number() && planned.number == 0) ||
                       (planned.kind == YamlValue::Bool && planned.number == 0) ||
                       (planned.kind == YamlValue::String && planned.text.empty());
    const std::string text  = falsy ? "" : planned.text;
    const std::string first = strip(text.substr(0, text.find(',')));
    static const char * const unknown[] = { "unknown", "und", "zxx", "None", "none", "null", "N/A" };
    if (!first.empty() && std::find(std::begin(unknown), std::end(unknown), first) == std::end(unknown)) {
        return first;
    }
    std::string found = detect ? detect(words) : "";
    if (std::find(TRAINING_LANGUAGES, TRAINING_LANGUAGES + TRAINING_LANGUAGE_COUNT, found) ==
        TRAINING_LANGUAGES + TRAINING_LANGUAGE_COUNT) {
        found = detect_language_by_script(words);
    }
    return found;
}

static std::string meta_text(const YamlValue & value) {
    if (value.kind == YamlValue::Null || (value.kind == YamlValue::Float && std::isnan(value.number))) {
        return "N/A";
    }
    const std::string text = strip(value.text);
    for (const char * missing : { "", "-1", "None", "none", "null", "N/A" }) {
        if (text == missing) {
            return "N/A";
        }
    }
    return text;
}

std::pair<std::string, std::string> format_condition(const Condition & c, const LanguageDetector & detect) {
    std::string timesignature = meta_text(c.timesignature);
    if (timesignature != "N/A") {
        timesignature = strip(replace_all(timesignature, "time signature", ""));
        if (timesignature.empty()) {
            timesignature = "N/A";
        }
    }
    const std::string metadata = "- bpm: " + meta_text(c.bpm) + "\n- timesignature: " + timesignature +
                                 "\n- keyscale: " + meta_text(c.keyscale) + "\n- duration: " +
                                 std::to_string((long long) std::ceil(c.duration_seconds)) + " seconds\n";
    const std::string prompt =
        "# Instruction\nGenerate audio semantic tokens based on the given conditions:\n\n# Caption\n" + c.caption +
        "\n\n# Metas\n" + metadata + "<|endoftext|>\n";
    const std::string lyric =
        "# Languages\n" + dit_language(c.vocal_language, c.lyrics, detect) + "\n\n# Lyric\n" + c.lyrics + "<|endoftext|>\n";
    return { prompt, lyric };
}

}  // namespace acemusic
