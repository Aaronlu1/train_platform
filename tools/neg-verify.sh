#!/bin/sh
# 负向验证：**每一条判据都拿坏的样本走一遍**，看它会不会红。
#
# ── 为什么它值得住在仓库里 ──────────────────────────────────────
#   上游那条规矩：「判据写完要【对着坏的那版跑一次】，不然你不知道它在测什么」；
#   ⭐ 而本工程又给它加了一面：**红要验，绿也要验**
#   （🧪 现场：`check-docs.sh` 第一版打印「✅ 干净」而退出码是 1 —— 只在非 verbose 那一路撒谎）。
#
# ⚠️ **它不在 `make check` 里** —— 它会**临时改工作区**（塞坏样本再还原），
#    而 `check` 那条路必须只读。⇒ 单独一条：`make neg`。
#
# ⚠️ 全程用 cp 备份再还原，⛔ **不用 `git checkout`** ——
#    工作区里常有**未提交**的改动，`git checkout` 会把它们一起冲掉。
#
# 用法：  sh tools/neg-verify.sh        （或 `make neg`）

set -u
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/.." && pwd)
cd "$REPO" || exit 9

T=$(mktemp -d) || exit 9
trap 'rm -rf "$T"' EXIT

pass=0
fail=0
expect() { # expect <期望的退出码> <说明> <实际退出码>
    if [ "$1" = "$3" ]; then
        echo "  ✅ $2：退出码 $3（要的就是它）"; pass=$((pass + 1))
    else
        echo "  ❌ $2：退出码 $3，**要的是 $1**"; fail=$((fail + 1))
    fi
}

echo "================ 0 · 绿的那一边：make check 该退 0 ================"
make check >"$T/green.log" 2>&1
expect 0 "make check（干净的树）" $?
tail -2 "$T/green.log" | sed 's/^/     /'

echo
echo "================ 1 · 文档体检：塞一条指向不存在的链接 ================"
cp docs/M1-SimIo-设计.md "$T/M1.md"
cat >> docs/M1-SimIo-设计.md <<'EOF'

（负向验证用）[坏链接](./这个文件不存在.md)
EOF
sh tools/check-docs.sh
expect 1 "check-docs 抓到坏链接" $?
cp "$T/M1.md" docs/M1-SimIo-设计.md

echo
echo "================ 2 · 跨节指代：塞一条指向不存在的节 ================"
cp docs/训练平台-方案.md "$T/方案.md"
cat >> docs/训练平台-方案.md <<'EOF'

（负向验证用）见 §77.7
EOF
sh tools/check-refs.sh
expect 1 "check-refs 抓到不存在的节" $?
cp "$T/方案.md" docs/训练平台-方案.md

echo
echo "================ 3 · 引号体检：双引号里塞一个反引号 ================"
cp bridge/run-sil.sh "$T/run-sil.sh"
cat >> bridge/run-sil.sh <<'EOF'

echo "这里有个 ` 反引号，会被当命令执行"
EOF
sh tools/check-quotes.sh
expect 1 "check-quotes 抓到双引号里的反引号" $?
cp "$T/run-sil.sh" bridge/run-sil.sh
chmod +x bridge/run-sil.sh

echo
echo "================ 4 · 文档体检「不是 git 仓库」那条断言 ================"
rm -rf "$T/not-a-repo"
mkdir -p "$T/not-a-repo"
cp tools/check-docs.sh "$T/not-a-repo/"
sh "$T/not-a-repo/check-docs.sh" >"$T/nogit.log" 2>&1
expect 2 "非 git 仓库里 check-docs 判红（不谎报干净）" $?
sed -n '1,3p' "$T/nogit.log" | sed 's/^/     /'

echo
echo "================ 5 · 躯体契约：把名字表弄坏一个字符 ================"
# ⭐ 这条判据最要紧的是 J3（名字逐字一致）—— 那就**弄坏一个字符**看它抓不抓得到。
cp bodies/sample/body.yaml "$T/toy.yaml"
sed -i "s/name: b_joint/name: b_jointX/" "$T/toy.yaml"
python3 -I tools/check-body.py "$T/toy.yaml" --wire bodies/sample/wire.txt >"$T/bad-body.log" 2>&1
expect 1 "check-body 抓到名字对不上（J3）" $?
grep -A1 "J3" "$T/bad-body.log" | head -2 | sed "s/^/     /"

echo
echo "================ 6 · 消费者判据：往代码里塞一个关节名 ================"
# ⭐ C2 是"移植 vs 分叉"的守门人 —— 那就**把关节名塞进消费者的代码里**，看它抓不抓得到。
#    ⚠️ 用的是**示意样例**那份 body.yaml（它的关节名是 a_joint）—— 不碰任何真机。
FAKE="$T/fake-consumer"
mkdir -p "$FAKE/runtime" "$FAKE/ported"
cp bodies/sample/body.yaml "$FAKE/body.yaml"
printf "ported: []\n" >"$FAKE/ported/ledger.yaml"
printf 'let x = "a_joint";\n' >"$FAKE/runtime/foo.rs"
python3 -I tools/check-consumer.py "$FAKE" >"$T/bad-consumer.log" 2>&1
expect 1 "check-consumer 抓到 C2（关节名外泄）" $?
grep -A1 "C2" "$T/bad-consumer.log" | head -2 | sed "s/^/     /"

echo
echo "================ 7 · 还原后，绿的仍然是绿的 ================"
make check >"$T/green2.log" 2>&1
expect 0 "make check（还原后）" $?
echo "     ⚠️ 工作区改动（应当只有本工程自己的、本来就该有的那些）："
git status --short | sed 's/^/       /'

echo
echo "================ 结果 ================"
echo "  过 $pass 条 · 挂 $fail 条"
[ "$fail" = 0 ] || exit 1
