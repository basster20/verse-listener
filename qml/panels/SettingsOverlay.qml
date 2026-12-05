import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import "../components"

/*
 * Settings, implemented from the VSL settings sheet
 * (DESIGN_SPEC §11): centred sheet with a --dark-150 navigation column on the
 * left and --dark-200 rows on the right. Original pages and their controls are
 * preserved; native-preview limitations are labelled rather than removed.
 */
Item {
    id: root
    objectName: "settingsSheet"

    property int page: App.ui.settingsPage
    readonly property var asr: App.asr
    // Form state for Settings → Audio → Custom commands. The phrase and
    // translation fields own their text; the action is kept here because the
    // shared Select never overwrites its bound value.
    property string customAction: "next_verse"

    // Declared on the sheet root, not on the Audio column: QML function scope
    // is the component, and a function on a child is not visible to that
    // child's descendants.
    function addCustomCommand() {
        var phrase = customPhrase.text.trim()
        if (phrase === "")
            return
        var action = root.customAction
        var translation = action === "switch_translation"
                          ? customTranslation.text.trim() : ""
        if (!root.asr.addCustomCommand(phrase, action, translation)) {
            App.notify(root.asr.customCommandError
                       || "That custom command could not be added")
            return
        }
        customPhrase.text = ""
        customTranslation.text = ""
        App.notify("Custom command added · ready for the next final transcript")
    }

    readonly property var pages: [
        { title: "Appearance", icon: "palette" },
        { title: "Scripture", icon: "book" },
        { title: "Audio", icon: "mic" },
        { title: "Language", icon: "globe" },
        { title: "Help", icon: "message" },
        { title: "Send feedback", icon: "send" }
    ]

    Rectangle {
        anchors.fill: parent
        color: Design.bgDeep
        opacity: 0.78

        MouseArea {
            anchors.fill: parent
            onClicked: App.ui.closeOverlay()
        }
    }

    Rectangle {
        id: sheet

        anchors.centerIn: parent
        width: Math.min(1366, root.width - 64)
        height: Math.min(843, root.height - 64)
        // VSL ModalShell geometry: rounded-[20px], flat dark-150 fill,
        // 1 px dark-200 boundary (no gradient, no shadow).
        radius: 20
        border.width: 1
        border.color: Design.surface1
        clip: true
        objectName: "settingsSheetPanel"
        color: Design.bgPanel

        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

        Row {
            anchors.fill: parent
            spacing: 0

            // ------------------------------------------------------- navigation
            Rectangle {
                id: nav

                width: Math.round(sheet.width * 435 / 1366)
                height: parent.height
                color: Design.bgPanel
                objectName: "settingsNav"

                Column {
                    id: navItems

                    x: 24
                    y: 28
                    width: parent.width - 48
                    spacing: 2

                    Text {
                        width: parent.width
                        text: "Settings"
                        color: Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: 22
                        font.weight: Font.DemiBold
                        font.letterSpacing: -0.5
                        bottomPadding: 16
                    }

                    Repeater {
                        model: root.pages

                        delegate: Item {
                            id: navRow
                            required property var modelData
                            required property int index

                            readonly property bool active: root.page === index

                            width: navItems.width
                            height: 44

                            Rectangle {
                                anchors.fill: parent
                                radius: 10
                                color: navRow.active ? Design.surface1 : (navArea.containsMouse ? Design.surface2 : "transparent")
                            }

                            Row {
                                anchors.left: parent.left
                                anchors.leftMargin: 12
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 10

                                Icon {
                                    name: navRow.modelData.icon
                                    size: 16
                                    color: navRow.active ? Design.accent : Design.textSecondary
                                    anchors.verticalCenter: parent.verticalCenter
                                }

                                Text {
                                    text: navRow.modelData.title
                                    color: navRow.active ? Design.accent : Design.textSecondary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 14
                                    font.weight: navRow.active ? Font.Medium : Font.Normal
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            MouseArea {
                                id: navArea
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: App.ui.setSettingsPage(navRow.index)
                            }
                        }
                    }
                }

                Column {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 24
                    spacing: 8

                    Rectangle {
                        width: planLabel.implicitWidth + 24
                        height: 28
                        radius: 14
                        color: Design.surface1
                        border.width: 1
                        border.color: Design.surface2

                        Text {
                            id: planLabel
                            anchors.centerIn: parent
                            text: "VSL Preview"
                            color: Design.textPrimary
                            font.family: Design.uiFamily
                            font.pixelSize: 11
                            font.weight: Font.Medium
                        }
                    }

                    Text {
                        text: "Build " + App.version
                        color: Design.textTertiary
                        font.family: Design.uiFamily
                        font.pixelSize: 10
                    }
                }
            }

            // ---------------------------------------------------------- content
            Item {
                width: sheet.width - nav.width
                height: parent.height

                Item {
                    id: contentHeader

                    width: parent.width
                    height: 100

                    Text {
                        anchors.left: parent.left
                        anchors.leftMargin: 28
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.pages[root.page].title
                        color: Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: 22
                        font.weight: Font.DemiBold
                        font.letterSpacing: -0.5
                    }

                    IconButton {
                        anchors.right: parent.right
                        anchors.rightMargin: 20
                        anchors.verticalCenter: parent.verticalCenter
                        icon: "close"
                        tooltip: "Close settings"
                        onClicked: App.ui.closeOverlay()
                    }

                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width
                        height: 1
                        color: Design.surface2
                    }
                }

                ScrollView {
                    id: scroll
                    objectName: "settingsScroll"

                    anchors.top: contentHeader.bottom
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    clip: true
                    contentWidth: availableWidth
                    // The body Column grows when the custom-command Repeater
                    // adds rows.  Without this explicit binding the Flickable's
                    // wheel range kept the height it saw before the rows were
                    // laid out, so the last commands could not be wheeled into
                    // view.  contentHeight follows the actual body height.
                    contentHeight: body.implicitHeight
                    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

                    ScrollBar.vertical: VslScrollBar {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                    }

                    Column {
                        id: body

                        x: 28
                        width: Math.max(0, scroll.availableWidth - 56)
                        topPadding: 4
                        bottomPadding: 28
                        spacing: 0

                        // Qt's Flickable wheel path limits one wheel sequence
                        // to the viewport it measured before this long page
                        // grew.  Custom-command rows are added dynamically, so
                        // an explicit wheel handler moves the one existing
                        // Flickable to its live contentHeight instead.  The
                        // scrollbar and keyboard remain the native controls.
                        WheelHandler {
                            acceptedDevices: PointerDevice.Mouse
                                             | PointerDevice.TouchPad
                            acceptedModifiers: Qt.NoModifier
                            onWheel: function (wheel) {
                                var flick = scroll.contentItem
                                if (!flick)
                                    return
                                var dy = wheel.pixelDelta.y !== 0
                                         ? wheel.pixelDelta.y
                                         : (wheel.angleDelta.y / 120) * 60
                                if (dy === 0)
                                    return
                                var maximum = Math.max(
                                    0, flick.contentHeight - flick.height)
                                flick.contentY = Math.max(
                                    0, Math.min(maximum, flick.contentY - dy))
                                wheel.accepted = true
                            }
                        }

                        // ----------------------------------------- Appearance
                        Column {
                            id: appearancePage
                            objectName: "appearancePage"
                            width: body.width
                            visible: root.page === 0

                            Text {
                                width: parent.width
                                text: "Colour theme"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: 15
                                font.weight: Font.Medium
                            }

                            Text {
                                width: parent.width
                                topPadding: 4
                                bottomPadding: 12
                                text: "The theme changes the operator interface only. Scripture presentation themes and live outputs are untouched."
                                color: Design.textSecondary
                                font.family: Design.uiFamily
                                font.pixelSize: 12
                                lineHeight: 1.5
                                wrapMode: Text.WordWrap
                            }

                            Grid {
                                id: themeGrid
                                width: parent.width
                                columns: width >= 590 ? 2 : 1
                                spacing: 10

                                Repeater {
                                    model: App.appearance.colourThemes

                                    delegate: Rectangle {
                                        id: themeCard
                                        required property var modelData

                                        readonly property bool active: App.appearance.colourTheme === modelData.id
                                        readonly property int columns: themeGrid.columns

                                        objectName: "colourTheme:" + modelData.id
                                        width: columns === 2 ? (themeGrid.width - themeGrid.spacing) / 2
                                                            : themeGrid.width
                                        height: 166
                                        radius: 12
                                        border.width: active ? 2 : 1
                                        border.color: active ? Design.accent : Design.buttonBorder
                                        // VSL selection cards are flat fills; the
                                        // previous gradient tile was invented depth.
                                        color: active ? Design.surface1 : Design.bgPanel

                                        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: App.appearance.setColourTheme(themeCard.modelData.id)
                                        }

                                        Item {
                                            anchors.left: parent.left
                                            anchors.right: parent.right
                                            anchors.top: parent.top
                                            anchors.margins: 10
                                            height: 74
                                            clip: true

                                            Rectangle {
                                                anchors.fill: parent
                                                radius: 8
                                                color: themeCard.modelData.preview.background
                                                border.width: 1
                                                border.color: Design.borderSubtle

                                                Rectangle {
                                                    anchors.fill: parent
                                                    anchors.margins: 8
                                                    radius: 5
                                                    color: themeCard.modelData.preview.panel

                                                    Rectangle {
                                                        anchors.left: parent.left
                                                        anchors.top: parent.top
                                                        anchors.bottom: parent.bottom
                                                        anchors.margins: 6
                                                        width: parent.width * 0.38
                                                        radius: 4
                                                        color: themeCard.modelData.preview.nested
                                                    }

                                                    Rectangle {
                                                        anchors.right: parent.right
                                                        anchors.top: parent.top
                                                        anchors.margins: 6
                                                        width: Math.max(34, parent.width * 0.26)
                                                        height: 18
                                                        radius: 5
                                                        color: themeCard.modelData.preview.button
                                                        border.width: 1
                                                        border.color: themeCard.modelData.preview.accent
                                                    }

                                                    Rectangle {
                                                        anchors.right: parent.right
                                                        anchors.bottom: parent.bottom
                                                        anchors.margins: 6
                                                        width: 20
                                                        height: 5
                                                        radius: 3
                                                        color: themeCard.modelData.preview.accent
                                                    }
                                                }
                                            }
                                        }

                                        Text {
                                            anchors.left: parent.left
                                            anchors.right: parent.right
                                            anchors.top: parent.top
                                            anchors.topMargin: 94
                                            anchors.leftMargin: 12
                                            anchors.rightMargin: 12
                                            text: themeCard.modelData.name
                                            color: Design.textPrimary
                                            font.family: Design.uiFamily
                                            font.pixelSize: 13
                                            font.weight: Font.Medium
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            anchors.left: parent.left
                                            anchors.right: parent.right
                                            anchors.bottom: parent.bottom
                                            anchors.leftMargin: 12
                                            anchors.rightMargin: 12
                                            anchors.bottomMargin: 10
                                            text: themeCard.active ? "Active · " + themeCard.modelData.description
                                                                   : themeCard.modelData.description
                                            color: themeCard.active ? Design.textSecondary : Design.textTertiary
                                            font.family: Design.uiFamily
                                            font.pixelSize: 10
                                            lineHeight: 1.4
                                            wrapMode: Text.WordWrap
                                            maximumLineCount: 2
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                            }

                            Text {
                                width: parent.width
                                topPadding: 22
                                text: "Workspace display mode"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: 15
                                font.weight: Font.Medium
                            }

                            Text {
                                width: parent.width
                                topPadding: 4
                                bottomPadding: 12
                                text: "Layout only. Switching modes leaves Bible selection, listening, outputs, Slides and Alerts running."
                                color: Design.textSecondary
                                font.family: Design.uiFamily
                                font.pixelSize: 12
                                lineHeight: 1.5
                                wrapMode: Text.WordWrap
                            }

                            Grid {
                                id: modeGrid
                                width: parent.width
                                columns: width >= 590 ? 3 : 1
                                spacing: 10

                                Repeater {
                                    model: App.appearance.workspaceModes

                                    delegate: Rectangle {
                                        id: modeCard
                                        required property var modelData

                                        readonly property bool active: App.appearance.workspaceMode === modelData.id

                                        objectName: "workspaceMode:" + modelData.id
                                        width: modeGrid.columns === 3
                                               ? (modeGrid.width - modeGrid.spacing * 2) / 3
                                               : modeGrid.width
                                        height: modeGrid.columns === 3 ? 112 : 82
                                        radius: 12
                                        border.width: active ? 2 : 1
                                        border.color: active ? Design.accent : Design.buttonBorder
                                        color: active ? Design.surface1 : Design.bgPanel

                                        Behavior on color { ColorAnimation { duration: 150; easing.type: Easing.OutCubic } }

                                        MouseArea {
                                            anchors.fill: parent
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: App.appearance.setWorkspaceMode(modeCard.modelData.id)
                                        }

                                        Column {
                                            anchors.fill: parent
                                            anchors.margins: 12
                                            spacing: 5

                                            Row {
                                                width: parent.width
                                                spacing: 7

                                                Icon {
                                                    name: modeCard.modelData.id === "standard" ? "grid"
                                                        : modeCard.modelData.id === "focus" ? "maximize" : "minus"
                                                    size: 14
                                                    color: modeCard.active ? Design.accent : Design.textSecondary
                                                }

                                                Text {
                                                    text: modeCard.modelData.name
                                                    color: Design.textPrimary
                                                    font.family: Design.uiFamily
                                                    font.pixelSize: 13
                                                    font.weight: Font.Medium
                                                }
                                            }

                                            Text {
                                                width: parent.width
                                                text: modeCard.modelData.description
                                                color: Design.textTertiary
                                                font.family: Design.uiFamily
                                                font.pixelSize: 10
                                                lineHeight: 1.45
                                                wrapMode: Text.WordWrap
                                                maximumLineCount: modeGrid.columns === 3 ? 3 : 2
                                                elide: Text.ElideRight
                                            }
                                        }
                                    }
                                }
                            }

                            Text {
                                width: parent.width
                                topPadding: 16
                                text: "Appearance is saved automatically. " + App.appearance.colourThemeName
                                      + " · " + App.appearance.workspaceModeName
                                color: Design.textTertiary
                                font.family: Design.uiFamily
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }
                        }

                        // ------------------------------------------ Scripture
                        Column {
                            width: body.width
                            visible: root.page === 1

                            SettingsRow {
                                label: "Semantic detection"
                                description: App.ui.semanticMode === "auto"
                                             ? "Auto sends an eligible semantic or quotation candidate to the shared presentation. Explicit references have their own mode."
                                             : "Manual: semantic candidates are retrieved but never sent automatically. Select a row and press Present."

                                Row {
                                    spacing: 2
                                    anchors.verticalCenter: parent.verticalCenter

                                    Repeater {
                                        model: ["Auto", "Manual"]

                                        delegate: Item {
                                            id: modeItem
                                            required property string modelData
                                            readonly property bool active: modelData.toLowerCase() === App.ui.semanticMode
                                            width: modeLabel.implicitWidth + 26
                                            height: 32

                                            Rectangle {
                                                anchors.fill: parent
                                                radius: 8
                                                color: modeItem.active ? Design.surface3 : "transparent"
                                            }

                                            Text {
                                                id: modeLabel
                                                anchors.centerIn: parent
                                                text: modeItem.modelData
                                                color: modeItem.active ? Design.textPrimary : Design.textTertiary
                                                font.family: Design.uiFamily
                                                font.pixelSize: 12
                                                font.weight: Font.Medium
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: App.ui.setSemanticMode(modeItem.modelData.toLowerCase())
                                            }
                                        }
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Explicit Scripture references"
                                description: App.ui.explicitMode === "auto"
                                             ? "Auto presents a validated spoken reference such as John 3:16 after shared arbitration. Manual keeps it as a candidate for confirmation."
                                             : "Manual: spoken references are detected and validated but never replace the presentation automatically."

                                Row {
                                    spacing: 2
                                    anchors.verticalCenter: parent.verticalCenter

                                    Repeater {
                                        model: ["Auto", "Manual"]

                                        delegate: Item {
                                            id: explicitModeItem
                                            required property string modelData
                                            readonly property bool active: modelData.toLowerCase() === App.ui.explicitMode
                                            width: explicitModeLabel.implicitWidth + 26
                                            height: 32

                                            Rectangle {
                                                anchors.fill: parent
                                                radius: 8
                                                color: explicitModeItem.active ? Design.surface3 : "transparent"
                                            }

                                            Text {
                                                id: explicitModeLabel
                                                anchors.centerIn: parent
                                                text: explicitModeItem.modelData
                                                color: explicitModeItem.active ? Design.textPrimary : Design.textTertiary
                                                font.family: Design.uiFamily
                                                font.pixelSize: 12
                                                font.weight: Font.Medium
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                cursorShape: Qt.PointingHandCursor
                                                onClicked: App.ui.setExplicitMode(explicitModeItem.modelData.toLowerCase())
                                            }
                                        }
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Translation"
                                description: "Used by the Bible browser, retrieval and presentation."

                                Select {
                                    width: 230
                                    fieldHeight: 36
                                    height: 36
                                    anchors.verticalCenter: parent.verticalCenter
                                    options: App.workspace.bibleTranslationOptions
                                    value: App.workspace.bibleTranslation.toLowerCase()
                                    onSelected: function (value) { App.setBibleTranslation(value) }
                                }
                            }

                            SettingsRow {
                                label: "Dot grid"
                                description: "Show the designer grid behind slide previews."

                                Toggle {
                                    checked: App.ui.grid
                                    anchors.verticalCenter: parent.verticalCenter
                                    onToggled: App.ui.toggleGrid()
                                }
                            }

                            SettingsRow {
                                label: "Output HUD"
                                description: "Draw the latency and channel overlay on output windows."

                                Toggle {
                                    checked: App.ui.debugHud
                                    anchors.verticalCenter: parent.verticalCenter
                                    onToggled: App.ui.toggleDebugHud()
                                }
                            }

                            SettingsRow {
                                label: "Measured output latency"
                                description: App.metrics.statsText + " · software swap milestone, not scanout"

                                AppButton {
                                    label: "Reset samples"
                                    compact: true
                                    onClicked: App.metrics.reset()
                                }
                            }

                            Repeater {
                                model: App.outputs.screens

                                delegate: SettingsRow {
                                    required property var modelData
                                    label: modelData.label
                                    description: "Device pixel ratio " + modelData.device_pixel_ratio

                                    Text {
                                        text: modelData.width + " × " + modelData.height
                                        color: Design.textSecondary
                                        font.family: Design.uiFamily
                                        font.pixelSize: 12
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Displays"
                                description: "Windows opened by VSL can be moved between displays from the Outputs sheet."

                                Row {
                                    spacing: 8
                                    anchors.verticalCenter: parent.verticalCenter

                                    AppButton {
                                        label: "Refresh"
                                        compact: true
                                        onClicked: App.refreshScreens()
                                    }

                                    AppButton {
                                        label: "Exit full screen"
                                        compact: true
                                        onClicked: App.exitFullScreens()
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Renderer"
                                description: App.environment
                            }
                        }

                        // ---------------------------------------------- Audio
                        Column {
                            objectName: "audioPage"
                            width: body.width
                            visible: root.page === 2

                            SettingsRow {
                                label: "Microphone"
                                description: root.asr.listening
                                             ? "Stop listening before changing the capture device."
                                             : (root.asr.microphoneName + " · one capture stream")

                                Row {
                                    spacing: 8
                                    anchors.verticalCenter: parent.verticalCenter

                                    Select {
                                        objectName: "audioMicrophone"
                                        width: 230
                                        fieldHeight: 36
                                        height: 36
                                        options: root.asr.microphoneOptions
                                        value: root.asr.microphoneIndex
                                        enabled: !root.asr.listening && !root.asr.channelTestActive
                                        onSelected: function (value) {
                                            if (!root.asr.selectMicrophone(value))
                                                App.notify("Stop listening or channel testing before changing the microphone")
                                        }
                                    }

                                    AppButton {
                                        label: "Refresh"
                                        compact: true
                                        enabled: !root.asr.listening && !root.asr.channelTestActive
                                        onClicked: root.asr.refreshDevices()
                                    }
                                }
                            }

                            SettingsRow {
                                visible: root.asr.inputChannelCount > 1
                                         || (root.asr.inputChannelCount === 1
                                             && !root.asr.inputChannelValid)
                                label: "Production input channel"
                                description: root.asr.inputDeviceStatus
                                             + " · one physical channel is isolated before transcription."

                                Select {
                                    objectName: "audioChannel"
                                    width: 230
                                    fieldHeight: 36
                                    height: 36
                                    options: root.asr.inputChannelOptions
                                    value: root.asr.inputChannelNumber
                                    enabled: !root.asr.listening && !root.asr.channelTestActive
                                    onSelected: function (value) {
                                        if (!root.asr.selectInputChannel(value))
                                            App.notify("Choose an available input channel")
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Input volume"
                                description: "Adjust microphone sensitivity · ±10 dB, applied before transcription."

                                ValueSlider {
                                    objectName: "micSensitivity"
                                    width: 294
                                    anchors.verticalCenter: parent.verticalCenter
                                    value: root.asr.micSensitivity
                                    from: 0
                                    to: 100
                                    stepSize: 1
                                    displayText: root.asr.micGainLabel
                                    onMoved: function (value) {
                                        root.asr.setMicSensitivity(Math.round(value))
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Input level"
                                description: root.asr.listening
                                             ? (root.asr.speechActive ? "Speech detected" : "Silence — listening")
                                             : "The meter moves only when capture is running."

                                AudioLevelMeter {
                                    objectName: "audioLevelMeter"
                                    anchors.verticalCenter: parent.verticalCenter
                                    active: root.asr.listening
                                    level: root.asr.level
                                }
                            }

                            SettingsRow {
                                label: "Test microphone"
                                description: root.asr.micCheck.status === "signal"
                                             ? "Audio reached VSL during the one-second check."
                                             : root.asr.micCheck.status === "silence"
                                               ? (root.asr.micCheck.hint || "No audio reached VSL. Check mute, permissions and the selected device.")
                                               : root.asr.micCheck.status === "unavailable"
                                                 ? (root.asr.micCheck.error || "The capture device is unavailable.")
                                                 : "Measures one second from the selected device; never changes Windows settings."

                                AppButton {
                                    label: root.asr.micCheck.status === "signal" ? "Tested" : "Test input"
                                    compact: true
                                    enabled: !root.asr.listening && !root.asr.channelTestActive
                                    onClicked: {
                                        root.asr.runMicCheck()
                                        App.notify("Checking microphone for one second…")
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Channel testing"
                                description: root.asr.channelTestError !== ""
                                             ? root.asr.channelTestError
                                             : root.asr.channelTestActive
                                               ? "Speak into each microphone; only the selected production channel enters transcription."
                                               : "Measure every physical input independently. Testing owns the one capture stream."

                                AppButton {
                                    objectName: "audioChannelTest"
                                    label: root.asr.channelTestActive ? "Stop testing" : "Test channels"
                                    compact: true
                                    enabled: !root.asr.listening && root.asr.inputDeviceAvailable
                                             && root.asr.inputChannelValid
                                    onClicked: {
                                        if (root.asr.channelTestActive) {
                                            root.asr.stopChannelTest()
                                        } else if (!root.asr.startChannelTest()) {
                                            App.notify(root.asr.channelTestError || "Channel testing could not start")
                                        } else {
                                            App.notify("Channel testing started · speak into one microphone at a time")
                                        }
                                    }
                                }
                            }

                            Column {
                                objectName: "audioChannelMeters"
                                width: parent.width
                                visible: root.asr.channelTestActive
                                spacing: 8
                                topPadding: 4
                                bottomPadding: 12

                                Repeater {
                                    model: root.asr.channelMetrics

                                    delegate: Row {
                                        required property var modelData
                                        width: parent.width
                                        height: 30
                                        spacing: 10

                                        Text {
                                            width: 88
                                            text: modelData.label
                                            color: Design.textSecondary
                                            font.family: Design.uiFamily
                                            font.pixelSize: 12
                                        }

                                        Rectangle {
                                            width: 210
                                            height: 8
                                            radius: 4
                                            color: Design.surface1
                                            anchors.verticalCenter: parent.verticalCenter

                                            Rectangle {
                                                width: Math.max(0, Math.min(1, modelData.level)) * parent.width
                                                height: parent.height
                                                radius: 4
                                                color: modelData.clipping ? "#e0a37d"
                                                       : modelData.active ? Design.success
                                                       : Design.textTertiary
                                            }
                                        }

                                        Text {
                                            width: 92
                                            text: modelData.active ? "Active"
                                                  : modelData.silent ? "Silent" : "Quiet"
                                            color: modelData.active ? Design.success : Design.textTertiary
                                            font.family: Design.uiFamily
                                            font.pixelSize: 11
                                        }

                                        Text {
                                            text: modelData.levelDb.toFixed(1) + " dB"
                                            color: Design.textTertiary
                                            font.family: Design.uiFamily
                                            font.pixelSize: 11
                                        }
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Transcription"
                                description: root.asr.statusText + " · " + root.asr.runtimeSummary

                                StatusPill {
                                    text: root.asr.available ? "Speech ready" : "Speech unavailable"
                                    tone: root.asr.available ? Design.success : "#e0a37d"
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            SettingsRow {
                                label: "Windows audio enhancements"
                                description: "VSL never changes Windows settings. If speech cuts out, open Settings → System → Sound, select this microphone and turn Audio enhancements off manually."

                                AppButton {
                                    label: "Open Sound settings"
                                    compact: true
                                    onClicked: App.openWindowsSoundSettings()
                                }
                            }

                            SettingsRow {
                                label: "Noise cancellation"
                                description: "Reduces fan, hum and room noise before transcription. Recommended for built-in laptop mics and noisy rooms."

                                Toggle {
                                    objectName: "noiseSuppression"
                                    checked: root.asr.noiseSuppressionEnabled
                                    anchors.verticalCenter: parent.verticalCenter
                                    onToggled: function (checked) {
                                        root.asr.setNoiseSuppression(checked)
                                        App.notify(checked
                                                   ? "Noise cancellation on · applied to the one capture stream"
                                                   : "Noise cancellation off · raw microphone audio")
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Voice commands"
                                description: "Allow hands-free control during sermons"

                                Toggle {
                                    objectName: "voiceCommandsEnabled"
                                    checked: root.asr.voiceCommandsEnabled
                                    anchors.verticalCenter: parent.verticalCenter
                                    onToggled: function (checked) {
                                        root.asr.setVoiceCommandsEnabled(checked)
                                    }
                                }
                            }

                            Column {
                                width: parent.width
                                topPadding: 18
                                bottomPadding: 18
                                spacing: 10
                                opacity: root.asr.voiceCommandsEnabled ? 1 : 0.45

                                Text {
                                    text: "COMMANDS"
                                    color: Design.textTertiary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 11
                                    font.weight: Font.Medium
                                    font.letterSpacing: 0.6
                                }

                                Text {
                                    text: "Switch translation"
                                    color: Design.textPrimary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 13
                                    font.weight: Font.Medium
                                }

                                Row {
                                    spacing: 6

                                    Repeater {
                                        model: ["give me NIV", "switch to ESV", "use King James"]

                                        delegate: Rectangle {
                                            required property string modelData
                                            width: chipText.implicitWidth + 18
                                            height: 30
                                            radius: 8
                                            color: Design.surface1
                                            border.width: 1
                                            border.color: Design.borderSubtle

                                            Text {
                                                id: chipText
                                                anchors.centerIn: parent
                                                text: modelData
                                                color: Design.textSecondary
                                                font.family: Design.uiFamily
                                                font.pixelSize: 11
                                            }
                                        }
                                    }
                                }

                                Rectangle {
                                    width: parent.width
                                    height: 1
                                    color: Design.surface2
                                }
                            }

                            // VSL custom-command editor: phrase, action,
                            // optional translation for a switch, and Add. The
                            // list above the form uses the same persisted rows
                            // the ASR service parses on a final transcript.
                            Column {
                                width: parent.width
                                bottomPadding: 20
                                spacing: 10

                                Text {
                                    text: "CUSTOM COMMANDS"
                                    color: Design.textTertiary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 11
                                    font.weight: Font.Medium
                                    font.letterSpacing: 0.6
                                }

                                Repeater {
                                    model: root.asr.customCommands

                                    delegate: Rectangle {
                                        id: customRow
                                        required property var modelData
                                        objectName: "customCommandRow:" + modelData.id
                                        width: parent.width
                                        height: 56
                                        radius: 8
                                        color: Design.surface1
                                        border.width: 1
                                        border.color: Design.borderSubtle

                                        Column {
                                            anchors.left: parent.left
                                            anchors.leftMargin: 12
                                            anchors.right: customRowActions.left
                                            anchors.rightMargin: 12
                                            anchors.verticalCenter: parent.verticalCenter
                                            spacing: 3

                                            Text {
                                                objectName: "customCommandPhraseLabel:"
                                                            + customRow.modelData.id
                                                width: parent.width
                                                text: "“" + customRow.modelData.phrase + "”"
                                                color: Design.textPrimary
                                                font.family: Design.uiFamily
                                                font.pixelSize: 12
                                                font.weight: Font.Medium
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                objectName: "customCommandActionLabel:"
                                                            + customRow.modelData.id
                                                width: parent.width
                                                text: customRow.modelData.actionLabel
                                                      + (customRow.modelData.action === "switch_translation"
                                                         && customRow.modelData.translation
                                                         ? " → " + customRow.modelData.translation : "")
                                                color: Design.textTertiary
                                                font.family: Design.uiFamily
                                                font.pixelSize: 10
                                                elide: Text.ElideRight
                                            }
                                        }

                                        Row {
                                            id: customRowActions
                                            anchors.right: parent.right
                                            anchors.rightMargin: 10
                                            anchors.verticalCenter: parent.verticalCenter
                                            spacing: 10

                                            Toggle {
                                                id: customToggle
                                                objectName: "customCommandEnabled:" + customRow.modelData.id
                                                anchors.verticalCenter: parent.verticalCenter
                                                checked: customRow.modelData.enabled
                                                onToggled: function (checked) {
                                                    root.asr.setCustomCommandEnabled(
                                                        customRow.modelData.id, checked)
                                                }
                                            }

                                            IconButton {
                                                objectName: "customCommandDelete:" + customRow.modelData.id
                                                icon: "trash"
                                                iconSize: 14
                                                buttonSize: 28
                                                tooltip: "Delete command"
                                                anchors.verticalCenter: parent.verticalCenter
                                                onClicked: root.asr.removeCustomCommand(
                                                               customRow.modelData.id)
                                            }
                                        }
                                    }
                                }

                                Row {
                                    width: parent.width
                                    spacing: 8

                                    Field {
                                        id: customPhrase
                                        objectName: "customCommandPhrase"
                                        height: 40
                                        width: Math.max(120, parent.width
                                                        - commandAction.width
                                                        - customAdd.width - 16
                                                        - (customTranslation.visible
                                                           ? customTranslation.width + 8 : 0))
                                        placeholderText: "Phrase, e.g. next slide"
                                        maximumLength: 160
                                        submitOnEnter: true
                                        onSubmitted: addCustomCommand()
                                    }

                                    Select {
                                        id: commandAction
                                        objectName: "customCommandAction"
                                        width: 150
                                        height: 40
                                        fieldHeight: 40
                                        options: root.asr.customCommandActions
                                        value: root.customAction
                                        onSelected: function (value) {
                                            root.customAction = value
                                        }
                                    }

                                    Field {
                                        id: customTranslation
                                        objectName: "customCommandTranslation"
                                        width: 84
                                        height: 40
                                        visible: root.customAction === "switch_translation"
                                        placeholderText: "ESV"
                                        maximumLength: 32
                                        submitOnEnter: true
                                        onSubmitted: addCustomCommand()
                                    }

                                    AppButton {
                                        id: customAdd
                                        objectName: "customCommandAdd"
                                        label: "Add"
                                        icon: "plus"
                                        compact: true
                                        height: 40
                                        enabled: customPhrase.text.trim() !== ""
                                                 && (root.customAction !== "switch_translation"
                                                     || customTranslation.text.trim() !== "")
                                        onClicked: addCustomCommand()
                                    }
                                }
                            }

                        }

                        // ------------------------------------------- Language
                        Column {
                            width: body.width
                            visible: root.page === 3

                            SettingsRow {
                                label: "Primary translation"
                                description: "One shared corpus and reference identity for browsing, search and presentation."

                                Select {
                                    objectName: "translationSelect"
                                    width: 250
                                    fieldHeight: 36
                                    height: 36
                                    options: App.workspace.bibleTranslationOptions
                                    value: App.workspace.bibleTranslation.toLowerCase()
                                    onSelected: function (value) {
                                        if (!App.setBibleTranslation(value))
                                            App.notify("That translation is not installed")
                                    }
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            SettingsRow {
                                label: "Install translation"
                                description: "Imports a validated JSON corpus. A partial or malformed file is rejected before it can become active."

                                AppButton {
                                    objectName: "installTranslationButton"
                                    label: App.translationImportBusy ? "Validating…" : "Install from file"
                                    compact: true
                                    icon: "upload"
                                    enabled: !App.translationImportBusy
                                    onClicked: translationInstallDialog.open()
                                }
                            }

                            SettingsRow {
                                label: "Available translations"
                                description: "KJV and ASV are public domain. OYCB, BIUO and BSRK are bundled under CC BY-SA 4.0. ESV, NASB, NIV, NKJV and NLT are bundled in this prototype build for validation while clearance is handled separately; they are not part of a public release."

                                StatusPill {
                                    text: App.workspace.bibleTranslationOptions.length + " installed"
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            Repeater {
                                model: App.workspace.bibleTranslationCatalog

                                delegate: SettingsRow {
                                    required property var modelData
                                    label: modelData.abbreviation + " · " + modelData.name
                                    description: modelData.language + " · " + modelData.licence
                                                 + (modelData.copyright ? " · " + modelData.copyright : "")
                                                 + (modelData.coverage ? " · " + modelData.coverage + " Bible" : "")
                                                 + (modelData.note ? " · " + modelData.note : "")

                                    Row {
                                        spacing: 8
                                        anchors.verticalCenter: parent.verticalCenter

                                        StatusPill {
                                            text: modelData.status === "installed" ? "Installed"
                                                 : modelData.status === "restricted" ? "Licence required"
                                                 : "Importable"
                                            tone: modelData.status === "installed" ? Design.success
                                                 : modelData.status === "restricted" ? "#e0a37d" : Design.textSecondary
                                        }

                                        AppButton {
                                            visible: modelData.status === "installed"
                                                     && modelData.bundled !== true
                                            label: "Remove"
                                            compact: true
                                            variant: "danger"
                                            onClicked: App.removeTranslation(modelData.id)
                                        }
                                    }
                                }
                            }

                            Text {
                                width: parent.width
                                topPadding: 18
                                text: "Bible text notices"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: 14
                                font.weight: Font.Medium
                            }

                            Repeater {
                                model: App.workspace.bibleTranslationCatalog

                                delegate: Text {
                                    required property var modelData
                                    width: parent.width
                                    visible: modelData.status === "installed"
                                    topPadding: 5
                                    text: modelData.attribution + "  "
                                          + (modelData.source ? "Source: " + modelData.source : "")
                                    color: Design.textTertiary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 10
                                    lineHeight: 1.45
                                    wrapMode: Text.WordWrap
                                }
                            }
                        }

                        // ----------------------------------------------- Help
                        Column {
                            width: body.width
                            visible: root.page === 4

                            SettingsRow {
                                label: "Keyboard shortcuts"
                                description: "Keyboard shortcuts are available throughout VSL."
                            }

                            Repeater {
                                model: [
                                    { keys: "Alt+L", action: "Go live: restore outputs to the presentation" },
                                    { keys: "Alt+B", action: "Blackout every output" },
                                    { keys: "Alt+C", action: "Clear every output" },
                                    { keys: "Ctrl+S", action: "Save changes to the active theme" },
                                    { keys: "Esc", action: "Close a sheet, or leave output full screen" },
                                    { keys: "F11", action: "Full screen on the focused output" }
                                ]

                                delegate: SettingsRow {
                                    required property var modelData
                                    label: modelData.action

                                    Rectangle {
                                        width: 52
                                        height: 26
                                        radius: 6
                                        color: Design.keycap
                                        border.width: 1
                                        border.color: Design.surface3
                                        anchors.verticalCenter: parent.verticalCenter

                                        Text {
                                            anchors.centerIn: parent
                                            text: modelData.keys
                                            color: Design.textPrimary
                                            font.family: Design.uiFamily
                                            font.pixelSize: 10
                                        }
                                    }
                                }
                            }

                            SettingsRow {
                                label: "About VSL"
                                description: "Scripture is rendered as live text over a composited background, never as a generated image. Preview and output share one presentation canvas."
                            }
                        }

                        // -------------------------------------- Send feedback
                        Column {
                            id: feedbackPage
                            width: body.width
                            visible: root.page === 5

                            property string feedbackKind: "bug"
                            property bool attachDiagnostics: false

                            SettingsRow {
                                label: "Destination"
                                description: App.feedbackConfigured
                                             ? "github.com/" + App.feedbackRepository
                                               + " · VSL opens a prefilled issue; you review and submit it on GitHub."
                                             : "Not configured. Set VSL_GITHUB_REPOSITORY (owner/repo) or add feedback.json with {\"repository\": \"owner/repo\"}. Nothing will be opened until then."

                                StatusPill {
                                    text: App.feedbackConfigured ? "Configured" : "Configuration required"
                                    tone: App.feedbackConfigured ? Design.success : "#e0a37d"
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }

                            SettingsRow {
                                label: "Type"
                                description: "The issue is labelled for the chosen report type."

                                Select {
                                    objectName: "feedbackKind"
                                    width: 200
                                    fieldHeight: 36
                                    height: 36
                                    anchors.verticalCenter: parent.verticalCenter
                                    value: feedbackPage.feedbackKind
                                    options: [
                                        { value: "bug", label: "Bug report" },
                                        { value: "feature", label: "Feature request" },
                                        { value: "general", label: "General feedback" }
                                    ]
                                    onSelected: function (value) { feedbackPage.feedbackKind = value }
                                }
                            }

                            SettingsRow {
                                label: "Title"
                                description: "A short summary; the body carries the detail."

                                Field {
                                    id: feedbackTitle
                                    objectName: "feedbackTitle"
                                    width: 340
                                    height: 40
                                    placeholderText: "Summary"
                                }
                            }

                            Text {
                                width: parent.width
                                text: "Message"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: 15
                                font.weight: Font.Medium
                            }

                            Rectangle {
                                width: parent.width
                                height: 190
                                radius: 10
                                color: Design.bgPanel
                                border.width: 1
                                border.color: Design.surface2

                                TextEdit {
                                    id: feedbackBody
                                    objectName: "feedbackBody"
                                    anchors.fill: parent
                                    anchors.margins: 14
                                    color: Design.textPrimary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 13
                                    wrapMode: TextEdit.Wrap
                                    clip: true
                                    selectByMouse: true
                                    textFormat: TextEdit.PlainText
                                }

                                Text {
                                    anchors.fill: parent
                                    anchors.margins: 14
                                    visible: feedbackBody.text.length === 0
                                    text: "Describe the problem, the expected behaviour, or your suggestion."
                                    color: Design.textTertiary
                                    font.family: Design.uiFamily
                                    font.pixelSize: 13
                                    wrapMode: Text.WordWrap
                                }
                            }

                            SettingsRow {
                                label: "Attach diagnostics"
                                description: "Optional: VSL version, OS, renderer, model readiness. Never microphone audio, transcript, Bible history, account data or keys."

                                Toggle {
                                    checked: feedbackPage.attachDiagnostics
                                    anchors.verticalCenter: parent.verticalCenter
                                    onToggled: feedbackPage.attachDiagnostics = checked
                                }
                            }

                            Row {
                                spacing: 10

                                AppButton {
                                    objectName: "feedbackOpen"
                                    label: "Open GitHub issue"
                                    variant: "primary"
                                    enabled: feedbackBody.text.trim().length > 0
                                    onClicked: App.openFeedback(feedbackPage.feedbackKind,
                                                                feedbackTitle.text,
                                                                feedbackBody.text,
                                                                feedbackPage.attachDiagnostics)
                                }

                                StatusPill {
                                    text: "Nothing is submitted by VSL"
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    onPageChanged: {
        if (scroll.contentItem)
            scroll.contentItem.contentY = 0
    }

    // The installer's file chooser is the Qt Quick dialog, not a widget
    // QFileDialog: VSL runs a QGuiApplication, so creating a QWidget aborts the
    // process. ``selectedFile`` is a file URL and Python decodes it.
    FileDialog {
        id: translationInstallDialog
        objectName: "translationInstallDialog"
        title: "Install Bible translation"
        nameFilters: ["Bible JSON (*.json)"]
        onAccepted: App.installTranslationFromPath(selectedFile.toString())
    }
}
