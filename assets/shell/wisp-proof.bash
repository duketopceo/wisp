# Wisp shell proof hook. Load it after your prompt setup: wispd proof on shell
#
# Wisp leaves a request just before it submits a line. PS0 marks the request
# started once bash has really read a command, and the first PROMPT_COMMAND
# entry answers it with the exit statuses and a hash of the command text. The
# command and its output are never written. Needs bash 5.1 or later.
# Each function turns tracing off for itself, so `set -x` cannot log the text.

__wisp_proof_start() {
    local -
    set +x
    [[ -n ${__wisp_proof_dir-} ]] || return 0
    local base=$__wisp_proof_dir/$$ id made
    if [[ -e $base.ans || -e $base.run ]]; then
        \command rm -f -- "$base.ans" "$base.run"
    fi
    [[ -f $base.req ]] || return 0
    { IFS= \builtin read -r id && IFS= \builtin read -r made; } < "$base.req"
    if [[ ${made-} =~ ^[0-9]+$ ]] \
        && (( EPOCHSECONDS - made <= 30 && made - EPOCHSECONDS <= 30 )); then
        \command mv -f -- "$base.req" "$base.run"
    else
        \command rm -f -- "$base.req"
    fi
    return 0
}

__wisp_proof_history() {
    local -
    set +x
    local HISTTIMEFORMAT= text
    text=$(\builtin history 1 2>/dev/null) || text=
    __wisp_proof_num=0
    __wisp_proof_text=
    if [[ $text =~ ^\ *([0-9]+)(\ |\*)\  ]]; then
        __wisp_proof_num=${BASH_REMATCH[1]}
        __wisp_proof_text=${text:${#BASH_REMATCH[0]}}
    fi
}

__wisp_proof_flag() {
    local -
    set +x
    local part word kind body first option i
    local -a parts words
    IFS='|' \builtin read -ra parts <<< "$1"
    for part in "${parts[@]}"; do
        \builtin read -ra words <<< "$part"
        i=0
        while [[ ${words[i]-} =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; do
            i=$((i + 1))
        done
        word=${words[i]-}
        if [[ ! $word =~ ^[A-Za-z0-9_./+-]+$ ]]; then
            \builtin printf unknown
            return 0
        fi
        kind=$(\builtin type -t -- "$word") || kind=
        if [[ $kind == alias ]]; then
            body=${BASH_ALIASES[$word]-}
            \builtin read -ra words <<< "$body"
            first=${words[0]-}
            if [[ $body == *[\;\&\|\<\>\$\`\(\)\{\}\\]* || $body == *$'\n'* \
                || $body == *' ' || ! $first =~ ^[A-Za-z0-9_./+-]+$ ]] \
                || [[ $first != "$word" && -n ${BASH_ALIASES[$first]-} ]] \
                || [[ $first =~ ^(echo|printf|true|false|:|test|eval|exec|sh|bash|source|\.|command|builtin|env|sudo|xargs|time|nohup)$ ]]; then
                \builtin printf alias
                return 0
            fi
            if \builtin declare -F -- "$first" >/dev/null; then
                \builtin printf function
                return 0
            fi
            for option in "${words[@]:1}"; do
                if [[ $option =~ ^--(help|version|dry-run|interactive|no-clobber|force|quiet|invert-match) ]] \
                    || [[ $word =~ ^(rm|rmdir|cp|mv|ln)$ && $option =~ ^-[A-Za-z]*[iInfu] ]] \
                    || [[ $word == grep && $option =~ ^-[A-Za-z]*[vqL] ]]; then
                    \builtin printf alias
                    return 0
                fi
            done
            if ! \builtin type -P -- "$first" >/dev/null \
                && [[ ! $first =~ ^(cd|pwd)$ ]]; then
                \builtin printf missing
                return 0
            fi
        elif [[ $kind == function ]]; then
            \builtin printf function
            return 0
        elif [[ $kind != file && $kind != builtin ]]; then
            \builtin printf missing
            return 0
        fi
    done
    \builtin printf -- -
}

__wisp_proof_prompt() {
    # the statuses first: any command before this line replaces them
    local status=$? pipes="${PIPESTATUS[*]}"
    local -
    set +x
    [[ -n ${__wisp_proof_dir-} ]] || return 0
    local base=$__wisp_proof_dir/$$ id sum=- flag=-
    if [[ ! -f $base.run ]]; then
        if [[ -e $base.req ]]; then
            \command rm -f -- "$base.req"
        fi
        return 0
    fi
    IFS= \builtin read -r id < "$base.run"
    if [[ ${PROMPT_COMMAND[0]-} != __wisp_proof_prompt ]]; then
        \command rm -f -- "$base.run" "$base.req"
        return 0
    fi
    __wisp_proof_history
    if [[ -n ${__wisp_proof_last-} ]] \
        && (( __wisp_proof_num == __wisp_proof_last + 1 )); then
        sum=$(\builtin printf '%s' "$__wisp_proof_text" | \command sha256sum) \
            || sum=-
        sum=${sum%% *}
        flag=$(__wisp_proof_flag "$__wisp_proof_text") || flag=unknown
    fi
    __wisp_proof_text=
    \builtin printf 'id %s\nstatus %s %s\nhash %s\nflag %s\n' \
        "$id" "$status" "$pipes" "$sum" "$flag" >| "$base.tmp" \
        && \command mv -f -- "$base.tmp" "$base.ans"
    \command rm -f -- "$base.run" "$base.req"
    return 0
}

__wisp_proof_mark() {
    local -
    set +x
    __wisp_proof_history
    __wisp_proof_last=$__wisp_proof_num
    __wisp_proof_text=
}

__wisp_proof_load() {
    [[ $- == *i* && ${BASH_SUBSHELL:-0} -eq 0 ]] || return 0
    (( BASH_VERSINFO[0] > 5 \
        || (BASH_VERSINFO[0] == 5 && BASH_VERSINFO[1] >= 1) )) || return 0
    \builtin shopt -q promptvars || return 0
    [[ -n ${XDG_RUNTIME_DIR-} ]] || return 0
    local dir=$XDG_RUNTIME_DIR/wisp-proof line name entry part
    local -a fields kept=()
    if [[ ! -d $dir ]]; then
        \command mkdir -m 700 -- "$dir" 2>/dev/null
    fi
    [[ -d $dir && ! -L $dir && -O $dir ]] || return 0
    \command chmod 700 -- "$dir" || return 0
    IFS= \builtin read -r line < "/proc/$$/stat" || return 0
    \builtin read -ra fields <<< "${line##*) }"
    [[ -n ${fields[19]-} ]] || return 0
    \builtin printf 'bash %s\n' "${fields[19]}" >| "$dir/$$.hook" || return 0
    __wisp_proof_dir=$dir

    for entry in "${PROMPT_COMMAND[@]}"; do
        for name in __wisp_proof_prompt __wisp_proof_mark; do
            entry=${entry//"$name;"/}
            entry=${entry//"$name"$'\n'/}
            entry=${entry//";$name"/}
            entry=${entry//$'\n'"$name"/}
            entry=${entry//"$name"/}
        done
        if [[ -n $entry ]]; then
            kept+=("$entry")
        fi
    done
    PROMPT_COMMAND=(__wisp_proof_prompt "${kept[@]}" __wisp_proof_mark)

    part='$(__wisp_proof_start)'
    PS0=${PS0-}
    PS0=$part${PS0//"$part"/}
}

__wisp_proof_load
