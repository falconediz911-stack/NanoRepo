# ==========================================
# NanoOS zsh
# Your own settings can go at the end of this file.
# ==========================================

# Completion (plus the extra completions from zsh-completions)
fpath=(/usr/share/zsh/site-functions $fpath)
autoload -Uz compinit
compinit -d "${XDG_CACHE_HOME:-$HOME/.cache}/zcompdump"
zstyle ':completion:*' menu select
zstyle ':completion:*' matcher-list 'm:{a-z}={A-Z}'
zstyle ':completion:*' list-colors "${(s.:.)LS_COLORS}"

# History
HISTFILE="$HOME/.zsh_history"
HISTSIZE=10000
SAVEHIST=10000
setopt HIST_IGNORE_DUPS HIST_IGNORE_SPACE SHARE_HISTORY

# Quality of life
setopt AUTO_CD INTERACTIVE_COMMENTS
bindkey -e
bindkey '^[[H' beginning-of-line
bindkey '^[[F' end-of-line
bindkey '^[[3~' delete-char
bindkey '^[[1;5C' forward-word
bindkey '^[[1;5D' backward-word
alias ls='ls --color=auto'
alias ll='ls -lh --color=auto'
alias la='ls -lAh --color=auto'
alias grep='grep --color=auto'

export PATH="$HOME/.local/bin:$PATH"

# Prompt: Arch's classic [user@host folder]$ (# as root), in the accent colour
# of the installed NanoOS theme (/etc/nanoos/theme); the Linux console gets
# the nearest basic colour.
typeset -A _nanoos_accent=(Obsidian '#9673ff' Glacier '#66c7e8' Frost '#a4dcf7'
                           Aurora '#6fd4a3' Ocean '#4fb8e6' Ember '#f0905f')
typeset -A _nanoos_accent16=(Obsidian magenta Glacier cyan Frost cyan
                             Aurora green Ocean blue Ember yellow)
_nanoos_theme=Obsidian
[[ -r /etc/nanoos/theme ]] && _nanoos_theme=${$(</etc/nanoos/theme)//[[:space:]]/}
if [[ $TERM == linux ]]; then
  _nanoos_prompt_colour=${_nanoos_accent16[$_nanoos_theme]:-magenta}
else
  # Terminals without 24-bit colour get the closest of their 256 colours.
  [[ $COLORTERM == (truecolor|24bit) ]] || zmodload zsh/nearcolor 2>/dev/null
  _nanoos_prompt_colour=${_nanoos_accent[$_nanoos_theme]:-'#9673ff'}
fi
PROMPT="%F{$_nanoos_prompt_colour}[%n@%m %1~]%(!.#.$)%f "
unset _nanoos_theme
RPROMPT=''

# Autosuggestions, then syntax highlighting (must load last)
[[ -f /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh ]] &&
    source /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh
[[ -f /usr/share/zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh ]] &&
    source /usr/share/zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh

# System info when a terminal opens (16-colour version on the Linux console)
if [[ -o interactive && -t 1 ]] && command -v fastfetch >/dev/null; then
    if [[ $TERM == linux && -f /usr/share/fastfetch/presets/nanoos-tty.jsonc ]]; then
        fastfetch -c nanoos-tty
    else
        fastfetch
    fi
fi
