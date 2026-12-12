; One Agent 桌面发行版：卸载脚本。
;
; 纪律（契约 DESKTOP-RELEASE 第 5 节）：
; 1. 卸载**默认保留**用户数据（%USERPROFILE%\.one-agent）；
; 2. 卸载时明确写出"用户数据保留在何处"；
; 3. "同时删除用户数据"是**单独一个选项**，要二次确认；
; 4. 安装包不含用户数据与密钥——这里删的只是用户自己机器上的运行数据。
;
; 三条实测出来的 NSIS 规矩（踩过的坑，写下来免得再踩）：
; 1. 宏的结束符是 **!macroend**，不是 !endmacro。写成 !endmacro 的话宏永远不闭合，
;    下一个 !macro 就变成"宏里定义宏"，报 "can't define a macro inside a macro!"；
; 2. 这里不用 LogicLib 的 ${If}：LogicLib 的条件靠宏体里再定义宏实现，
;    放在自定义宏里同样会撞上上面那条规矩。一律用原生 NSIS 语法；
; 3. 提示语里的换行写 **$\n**。写 $$ 会被当成"转义美元符"，
;    后面跟非 n 字符时 NSIS 会当成未知变量并报错（warning 被当 error，构建立刻失败）。

!define ONE_AGENT_DATA_DIR "$PROFILE\.one-agent"

; 变量必须在全局作用域声明（NSIS 不允许在函数里声明 Var）。
; 只在"构建卸载器"那一次编译里声明：这个变量只有卸载流程用得上。
; 在安装包本体那次编译里它一次也没被引用，NSIS 会警告
; "Variable not referenced or never set" ——而 electron-builder 把警告当错误，构建会直接失败。
!ifdef BUILD_UNINSTALLER
  Var deleteOneAgentData
!endif

; 卸载开始时：问要不要连用户数据一起删（默认不删），并写清数据在哪儿。
; 这段就是"卸载界面上的说明"——用户看得见数据保留在何处。
!macro customUnInit
  StrCpy $deleteOneAgentData "0"
  ; 静默卸载（/S）不弹窗，按默认保留处理。
  IfSilent un_init_done
  MessageBox MB_YESNO|MB_ICONQUESTION "用户数据保留在：${ONE_AGENT_DATA_DIR}$\n$\n是否同时删除用户数据？$\n$\n选择“否”将保留全部数据（任务、会话、知识与配置）。" IDNO un_init_done
  ; 选了"是"还要再确认一次：删掉就回不来了。
  MessageBox MB_YESNO|MB_ICONEXCLAMATION "确认删除 ${ONE_AGENT_DATA_DIR} 及其中的全部内容？$\n$\n此操作不可恢复。" IDNO un_init_done
  StrCpy $deleteOneAgentData "1"
  un_init_done:
!macroend

; 真正的删除动作：只在这里做，且必须先确认过。
!macro customUnInstall
  StrCmp $deleteOneAgentData "1" one_agent_delete_data one_agent_keep_data
  one_agent_delete_data:
    DetailPrint "正在删除用户数据：${ONE_AGENT_DATA_DIR}"
    RMDir /r "${ONE_AGENT_DATA_DIR}"
    Goto one_agent_data_done
  one_agent_keep_data:
    DetailPrint "用户数据保留在：${ONE_AGENT_DATA_DIR}"
  one_agent_data_done:
!macroend
