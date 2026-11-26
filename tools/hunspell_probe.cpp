// hunspell_probe.cpp - libhunspell API 版の一括照合ツール
//
// Hunspell 1.7.2 の CLI は日本語の形態素出力にバグがあるため、API を直接使う。
// stdin から 1 行 1 語を読み、word<TAB>spell<TAB>st1;st2... を出力する。
//
// ビルド:
//   g++ hunspell_probe.cpp -o hunspell_probe $(pkg-config --cflags --libs hunspell)
// 使用:
//   ./hunspell_probe ja_JP.aff ja_JP.dic < words.txt

#include <hunspell/hunspell.hxx>

#include <algorithm>
#include <iostream>
#include <set>
#include <string>
#include <vector>

static std::vector<std::string> st_tags(const std::vector<std::string>& analyses) {
    std::set<std::string> out;
    for (const auto& a : analyses) {
        std::size_t pos = 0;
        while ((pos = a.find("st:", pos)) != std::string::npos) {
            pos += 3;
            std::size_t end = a.find(' ', pos);
            std::string tag = a.substr(pos, end == std::string::npos ? std::string::npos : end - pos);
            if (!tag.empty()) out.insert(tag);
            if (end == std::string::npos) break;
            pos = end + 1;
        }
    }
    return std::vector<std::string>(out.begin(), out.end());
}

int main(int argc, char** argv) {
    if (argc < 3) {
        std::cerr << "usage: " << argv[0] << " <aff> <dic> < words\n";
        return 1;
    }
    Hunspell hs(argv[1], argv[2]);
    std::string word;
    while (std::getline(std::cin, word)) {
        if (!word.empty() && word.back() == '\r') word.pop_back();
        if (word.empty()) continue;
        auto tags = st_tags(hs.analyze(word));
        std::cout << word << '\t' << (hs.spell(word) ? 1 : 0) << '\t';
        for (std::size_t i = 0; i < tags.size(); ++i) {
            if (i) std::cout << ';';
            std::cout << tags[i];
        }
        std::cout << '\n';
    }
    return 0;
}
