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
        opacity: root.visible ? 0.72 : 0
        Behavior on opacity { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutCubic } }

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
        radius: 16
        border.width: 1
        border.color: Design.buttonBorder
        clip: true
        objectName: "settingsSheetPanel"
        color: Design.bgPanel

        // Same entrance as Modal: scale .97 -> 1, fade and a 6 px rise.
        scale: root.visible ? 1 : 0.97
        opacity: root.visible ? 1 : 0
        transform: Translate {
            y: root.visible ? 0 : 6
            Behavior on y { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutQuint } }
        }
        Behavior on scale { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutQuint } }
        Behavior on opacity { NumberAnimation { duration: Design.motionSlow; easing.type: Easing.OutCubic } }
        Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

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
                        font.pixelSize: Design.fontDisplay
                        font.weight: Font.DemiBold
                        font.letterSpacing: -0.5 * Design.trackingScale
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
                            height: Math.round(44 * Design.uiScale)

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
                                    font.pixelSize: Design.fontTitle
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
                        height: Math.round(28 * Design.uiScale)
                        radius: 14
                        color: Design.surface1
                        border.width: 1
                        border.color: Design.surface2

                        Text {
                            id: planLabel
                            anchors.centerIn: parent
                            text: "LVX Preview"
                            color: Design.textPrimary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontSmall
                            font.weight: Font.Medium
                        }
                    }

                    Text {
                        text: "Build " + App.version
                        color: Design.textTertiary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontCaption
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
                        font.pixelSize: Design.fontDisplay
                        font.weight: Font.DemiBold
                        font.letterSpacing: -0.5 * Design.trackingScale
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
                                font.pixelSize: Design.fontHeading
                                font.weight: Font.Medium
                            }

                            Text {
                                width: parent.width
                                topPadding: 4
                                bottomPadding: 12
                                text: "The theme changes the operator interface only. Scripture presentation themes and live outputs are untouched."
                                color: Design.textSecondary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontLabel
                                lineHeight: 1.5
                                wrapMode: Text.WordWrap
                            }

                            // Caption metrics reserve the description lines,
                            // so every card in a row has the same height and
                            // its name sits at the same baseline.
                            FontMetrics {
                                id: captionMetrics
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontCaption
                            }

                            Grid {
                                id: themeGrid
                                width: parent.width
                                // Three across from the 1280 px window up; the
                                // name of the longest theme still fits a card.
                                columns: width >= 740 ? 3 : width >= 500 ? 2 : 1
                                spacing: 12

                                readonly property int cardPadding: 10
                                readonly property int cardWidth: Math.floor((width - spacing * (columns - 1)) / columns)
                                readonly property int descriptionHeight: Math.ceil(captionMetrics.lineSpacing * 1.4) * 2

                                Repeater {
                                    model: App.appearance.colourThemes

                                    delegate: Rectangle {
                                        id: themeCard
                                        required property var modelData

                                        readonly property bool active: App.appearance.colourTheme === modelData.id

                                        objectName: "colourTheme:" + modelData.id
                                        width: themeGrid.cardWidth
                                        height: cardBody.implicitHeight + themeGrid.cardPadding * 2
                                        radius: 12
                                        border.width: active ? 2 : 1
                                        border.color: active ? Design.accent : Design.buttonBorder
                                        color: active || cardArea.containsMouse ? Design.surface1 : Design.bgPanel

                                        Accessible.role: Accessible.RadioButton
                                        Accessible.name: modelData.name
                                        Accessible.description: modelData.description
                                        Accessible.checked: active

                                        Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

                                        MouseArea {
                                            id: cardArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: App.appearance.setColourTheme(themeCard.modelData.id)
                                        }

                                        Column {
                                            id: cardBody
                                            x: themeGrid.cardPadding
                                            y: themeGrid.cardPadding
                                            width: parent.width - themeGrid.cardPadding * 2

                                            // The theme's gradient and pattern, with a
                                            // miniature of its chrome on top of it.
                                            Item {
                                                id: swatch
                                                width: parent.width
                                                height: Math.round(width * 0.36)

                                                ThemeArt {
                                                    anchors.fill: parent
                                                    radius: 8
                                                    stops: themeCard.modelData.gradient
                                                    pattern: themeCard.modelData.pattern
                                                    patternScale: themeCard.modelData.patternScale
                                                    strength: 0.42
                                                    angle: 18
                                                }

                                                Rectangle {
                                                    anchors.right: parent.right
                                                    anchors.bottom: parent.bottom
                                                    anchors.margins: Math.round(parent.height * 0.12)
                                                    width: Math.round(parent.width * 0.44)
                                                    height: Math.round(parent.height * 0.62)
                                                    radius: 6
                                                    color: themeCard.modelData.preview.panel
                                                    border.width: 1
                                                    border.color: themeCard.modelData.preview.button

                                                    Rectangle {
                                                        x: 8
                                                        y: 8
                                                        width: Math.round(parent.width * 0.46)
                                                        height: 4
                                                        radius: 2
                                                        color: themeCard.modelData.preview.text
                                                        opacity: 0.85
                                                    }

                                                    Rectangle {
                                                        x: 8
                                                        y: 16
                                                        width: Math.round(parent.width * 0.3)
                                                        height: 4
                                                        radius: 2
                                                        color: themeCard.modelData.preview.text
                                                        opacity: 0.4
                                                    }

                                                    Rectangle {
                                                        anchors.left: parent.left
                                                        anchors.bottom: parent.bottom
                                                        anchors.margins: 8
                                                        width: Math.round(parent.width * 0.42)
                                                        height: Math.round(parent.height * 0.34)
                                                        radius: 3
                                                        color: themeCard.modelData.preview.nested
                                                    }

                                                    Rectangle {
                                                        anchors.right: parent.right
                                                        anchors.bottom: parent.bottom
                                                        anchors.margins: 8
                                                        width: Math.round(parent.width * 0.34)
                                                        height: Math.round(parent.height * 0.24)
                                                        radius: height / 2
                                                        color: themeCard.modelData.preview.accent
                                                    }
                                                }

                                                // Selected: an accent check on the swatch, in
                                                // place of the old "Active ·" text prefix that
                                                // made the description reflow.
                                                Rectangle {
                                                    anchors.left: parent.left
                                                    anchors.top: parent.top
                                                    anchors.margins: 8
                                                    width: Math.round(22 * Design.uiScale)
                                                    height: width
                                                    radius: width / 2
                                                    color: Design.accent
                                                    opacity: themeCard.active ? 1 : 0
                                                    visible: opacity > 0

                                                    Behavior on opacity { NumberAnimation { duration: Design.motionFast; easing.type: Easing.OutCubic } }

                                                    Icon {
                                                        anchors.centerIn: parent
                                                        name: "check"
                                                        size: Math.round(13 * Design.uiScale)
                                                        color: "#ffffff"
                                                    }
                                                }
                                            }

                                            Item { width: 1; height: 10 }

                                            Text {
                                                width: parent.width
                                                text: themeCard.modelData.name
                                                color: Design.textPrimary
                                                font.family: Design.uiFamily
                                                font.pixelSize: Design.fontBody
                                                font.weight: Font.Medium
                                                elide: Text.ElideRight
                                            }

                                            Item { width: 1; height: 3 }

                                            // The box reserves two lines; the text itself is
                                            // never height-bound, so only the line limit can
                                            // shorten it.
                                            Item {
                                                width: parent.width
                                                height: themeGrid.descriptionHeight

                                                Text {
                                                    width: parent.width
                                                    text: themeCard.modelData.description
                                                    color: themeCard.active ? Design.textSecondary : Design.textTertiary
                                                    font.family: Design.uiFamily
                                                    font.pixelSize: Design.fontCaption
                                                    lineHeight: 1.4
                                                    wrapMode: Text.WordWrap
                                                    maximumLineCount: 2
                                                    elide: Text.ElideRight
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            Item { width: 1; height: 10 }

                            SettingsRow {
                                objectName: "themePatternRow"
                                label: "Theme pattern"
                                description: "Draws the colour theme's pattern faintly across the navigation bar and panels. Turn it off for plain surfaces."

                                Toggle {
                                    objectName: "themePatternToggle"
                                    checked: App.appearance.patternEnabled
                                    anchors.verticalCenter: parent.verticalCenter
                                    onToggled: function (checked) { App.appearance.setPatternEnabled(checked) }
                                }
                            }

                            Text {
                                width: parent.width
                                topPadding: 26
                                text: "Workspace display mode"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontHeading
                                font.weight: Font.Medium
                            }

                            Text {
                                width: parent.width
                                topPadding: 4
                                bottomPadding: 12
                                text: "Layout only. Switching modes leaves Bible selection, listening, outputs, Slides and Alerts running."
                                color: Design.textSecondary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontLabel
                                lineHeight: 1.5
                                wrapMode: Text.WordWrap
                            }

                            Grid {
                                id: modeGrid
                                width: parent.width
                                columns: width >= 590 ? 3 : 1
                                spacing: 12

                                readonly property int descriptionLines: columns === 3 ? 3 : 2

                                Repeater {
                                    model: App.appearance.workspaceModes

                                    delegate: Rectangle {
                                        id: modeCard
                                        required property var modelData

                                        readonly property bool active: App.appearance.workspaceMode === modelData.id

                                        objectName: "workspaceMode:" + modelData.id
                                        width: modeGrid.columns === 3
                                               ? Math.floor((modeGrid.width - modeGrid.spacing * 2) / 3)
                                               : modeGrid.width
                                        height: modeBody.implicitHeight + 28
                                        radius: 12
                                        border.width: active ? 2 : 1
                                        border.color: active ? Design.accent : Design.buttonBorder
                                        color: active || modeArea.containsMouse ? Design.surface1 : Design.bgPanel

                                        Accessible.role: Accessible.RadioButton
                                        Accessible.name: modelData.name
                                        Accessible.description: modelData.description
                                        Accessible.checked: active

                                        Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }

                                        MouseArea {
                                            id: modeArea
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: App.appearance.setWorkspaceMode(modeCard.modelData.id)
                                        }

                                        Column {
                                            id: modeBody
                                            x: 14
                                            y: 14
                                            width: parent.width - 28
                                            spacing: 6

                                            // Icon and name share one centre line.
                                            Item {
                                                width: parent.width
                                                height: Math.max(modeIcon.height, modeName.implicitHeight)

                                                Icon {
                                                    id: modeIcon
                                                    anchors.left: parent.left
                                                    anchors.verticalCenter: parent.verticalCenter
                                                    name: modeCard.modelData.id === "standard" ? "grid"
                                                        : modeCard.modelData.id === "focus" ? "maximize" : "minus"
                                                    size: Math.round(15 * Design.uiScale)
                                                    color: modeCard.active ? Design.accent : Design.textSecondary
                                                }

                                                Text {
                                                    id: modeName
                                                    anchors.left: modeIcon.right
                                                    anchors.leftMargin: 8
                                                    anchors.right: parent.right
                                                    anchors.verticalCenter: parent.verticalCenter
                                                    text: modeCard.modelData.name
                                                    color: Design.textPrimary
                                                    font.family: Design.uiFamily
                                                    font.pixelSize: Design.fontBody
                                                    font.weight: Font.Medium
                                                    elide: Text.ElideRight
                                                }
                                            }

                                            Item {
                                                width: parent.width
                                                height: Math.ceil(captionMetrics.lineSpacing * 1.45) * modeGrid.descriptionLines

                                                Text {
                                                    width: parent.width
                                                    text: modeCard.modelData.description
                                                    color: Design.textTertiary
                                                    font.family: Design.uiFamily
                                                    font.pixelSize: Design.fontCaption
                                                    lineHeight: 1.45
                                                    wrapMode: Text.WordWrap
                                                    maximumLineCount: modeGrid.descriptionLines
                                                    elide: Text.ElideRight
                                                }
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
                                font.pixelSize: Design.fontCaption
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
                                             ? "Auto: the top 5 matches are listed as you speak, and the best one goes live only when its match reaches "
                                               + App.ui.semanticThreshold + "% and clearly beats the next verse. Explicit references have their own mode."
                                             : "Manual: the top 5 matches are listed but never sent automatically. Select a row and press Present."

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
                                            height: Math.round(32 * Design.uiScale)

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
                                                font.pixelSize: Design.fontLabel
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
                                label: "Auto-send threshold"
                                description: "How close a paraphrase or quotation must match a verse before Auto sends it. "
                                             + "Word-for-word quotes match 100%; close paraphrases 70–80%; ordinary talk stays below about 67%. "
                                             + "Higher is stricter."

                                Select {
                                    objectName: "semanticThresholdSelect"
                                    width: Math.round(110 * Design.uiScale)
                                    fieldHeight: Math.round(36 * Design.uiScale)
                                    height: Math.round(36 * Design.uiScale)
                                    anchors.verticalCenter: parent.verticalCenter
                                    options: App.ui.semanticThresholdOptions
                                    value: String(App.ui.semanticThreshold)
                                    onSelected: function (value) {
                                        App.ui.setSemanticThreshold(parseInt(value))
                                        App.notify("Auto-send threshold: " + value + "%")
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
                                            height: Math.round(32 * Design.uiScale)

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
                                                font.pixelSize: Design.fontLabel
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
                                    width: Math.round(230 * Design.uiScale)
                                    fieldHeight: Math.round(36 * Design.uiScale)
                                    height: Math.round(36 * Design.uiScale)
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
                                        font.pixelSize: Design.fontLabel
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Displays"
                                description: "Windows opened by LVX can be moved between displays from the Outputs sheet."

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
                                        width: Math.round(230 * Design.uiScale)
                                        fieldHeight: Math.round(36 * Design.uiScale)
                                        height: Math.round(36 * Design.uiScale)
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
                                description: (root.asr.inputChannelNotice !== ""
                                              ? root.asr.inputChannelNotice
                                              : root.asr.inputDeviceStatus
                                                + (root.asr.listening
                                                   ? " · switches live; only this channel is transcribed."
                                                   : " · one physical channel is isolated before transcription."))
                                             + (root.asr.inputPathNote !== "" ? "\n" + root.asr.inputPathNote : "")

                                Select {
                                    objectName: "audioChannel"
                                    width: Math.round(230 * Design.uiScale)
                                    fieldHeight: Math.round(36 * Design.uiScale)
                                    height: Math.round(36 * Design.uiScale)
                                    options: root.asr.inputChannelOptions
                                    value: root.asr.inputChannelNumber
                                    enabled: root.asr.inputChannelEditable
                                    onSelected: function (value) {
                                        if (!root.asr.selectInputChannel(value))
                                            App.notify(root.asr.inputChannelNotice
                                                       || "Choose an available input channel")
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Input volume"
                                description: "Adjust microphone sensitivity · ±10 dB, applied before transcription."

                                ValueSlider {
                                    objectName: "micSensitivity"
                                    width: Math.round(294 * Design.uiScale)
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
                                             ? "Audio reached LVX during the one-second check."
                                             : root.asr.micCheck.status === "silence"
                                               ? (root.asr.micCheck.hint || "No audio reached LVX. Check mute, permissions and the selected device.")
                                               : root.asr.micCheck.status === "unavailable"
                                                 ? (root.asr.micCheck.error || "The capture device is unavailable.")
                                                 : root.asr.inputChannelCount > 1
                                                   ? "Measures one second of the device's mono signal, not one channel; use Channel testing to check each input."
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
                                               : root.asr.listening
                                                 ? "Live meters below show every physical input while listening."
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
                                id: channelMeters
                                objectName: "audioChannelMeters"
                                width: parent.width
                                visible: root.asr.channelMetersActive
                                spacing: 8
                                topPadding: 4
                                bottomPadding: 12

                                // Production meters are polled only while they
                                // are on screen (effective visibility, so a
                                // closed overlay or another page stops them).
                                onVisibleChanged: root.asr.setChannelMetersWatched(visible)
                                Component.onCompleted: root.asr.setChannelMetersWatched(visible)
                                Component.onDestruction: root.asr.setChannelMetersWatched(false)

                                Text {
                                    objectName: "audioChannelDuplicateWarning"
                                    width: parent.width
                                    visible: text !== ""
                                    text: root.asr.channelDuplicateWarning
                                    wrapMode: Text.WordWrap
                                    color: "#e0a37d"
                                    font.family: Design.uiFamily
                                    font.pixelSize: Design.fontSmall
                                }

                                Repeater {
                                    model: channelMeters.visible ? root.asr.channelMetrics : []

                                    delegate: Row {
                                        required property var modelData
                                        width: parent.width
                                        height: Math.round(30 * Design.uiScale)
                                        spacing: 10

                                        Text {
                                            width: Math.round(88 * Design.uiScale)
                                            text: modelData.selected ? modelData.label + " ●" : modelData.label
                                            color: modelData.selected ? Design.accent : Design.textSecondary
                                            font.family: Design.uiFamily
                                            font.pixelSize: Design.fontLabel
                                        }

                                        Rectangle {
                                            width: Math.round(210 * Design.uiScale)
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
                                            width: Math.round(92 * Design.uiScale)
                                            text: modelData.duplicateOf > 0 ? "Same as Ch " + modelData.duplicateOf
                                                  : modelData.active ? "Active"
                                                  : modelData.silent ? "Silent" : "Quiet"
                                            color: modelData.duplicateOf > 0 ? "#e0a37d"
                                                   : modelData.active ? Design.success : Design.textTertiary
                                            font.family: Design.uiFamily
                                            font.pixelSize: Design.fontSmall
                                        }

                                        Text {
                                            text: modelData.levelDb.toFixed(1) + " dB"
                                            color: Design.textTertiary
                                            font.family: Design.uiFamily
                                            font.pixelSize: Design.fontSmall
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
                                label: "Speech acceleration"
                                description: root.asr.accelerationDescription

                                Row {
                                    spacing: 2
                                    anchors.verticalCenter: parent.verticalCenter

                                    Repeater {
                                        model: [
                                            { value: "cpu", label: "CPU" },
                                            { value: "nvidia", label: "NVIDIA GPU" }
                                        ]

                                        delegate: Item {
                                            id: accelItem
                                            required property var modelData
                                            readonly property bool active: modelData.value === root.asr.speechAcceleration
                                            // NVIDIA needs the card and its runtime; CPU is always available.
                                            readonly property bool usable: modelData.value === "cpu"
                                                                           || (root.asr.accelerationStatus.gpuFound === true
                                                                               && root.asr.accelerationStatus.runtimeInstalled === true)
                                            objectName: "speechAcceleration:" + modelData.value
                                            width: accelLabel.implicitWidth + 26
                                            height: Math.round(32 * Design.uiScale)
                                            opacity: usable ? 1.0 : 0.45

                                            Rectangle {
                                                anchors.fill: parent
                                                radius: 8
                                                color: accelItem.active ? Design.surface3 : "transparent"
                                            }

                                            Text {
                                                id: accelLabel
                                                anchors.centerIn: parent
                                                text: accelItem.modelData.label
                                                color: accelItem.active ? Design.textPrimary : Design.textTertiary
                                                font.family: Design.uiFamily
                                                font.pixelSize: Design.fontLabel
                                                font.weight: Font.Medium
                                            }

                                            MouseArea {
                                                anchors.fill: parent
                                                enabled: accelItem.usable
                                                cursorShape: accelItem.usable ? Qt.PointingHandCursor : Qt.ArrowCursor
                                                onClicked: {
                                                    var wasActive = accelItem.active
                                                    var label = accelItem.modelData.label
                                                    if (root.asr.setSpeechAcceleration(accelItem.modelData.value)
                                                            && !wasActive)
                                                        App.notify("Speech acceleration: " + label
                                                                   + " · applies the next time LVX starts")
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            SettingsRow {
                                label: "Windows audio enhancements"
                                description: "LVX never changes Windows settings. If speech cuts out, open Settings → System → Sound, select this microphone and turn Audio enhancements off manually."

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
                                    font.pixelSize: Design.fontSmall
                                    font.weight: Font.Medium
                                    font.letterSpacing: 0.6
                                }

                                Text {
                                    text: "Switch translation"
                                    color: Design.textPrimary
                                    font.family: Design.uiFamily
                                    font.pixelSize: Design.fontBody
                                    font.weight: Font.Medium
                                }

                                Row {
                                    spacing: 6

                                    Repeater {
                                        model: ["give me NIV", "switch to ESV", "use King James"]

                                        delegate: Rectangle {
                                            required property string modelData
                                            width: chipText.implicitWidth + 18
                                            height: Math.round(30 * Design.uiScale)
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
                                                font.pixelSize: Design.fontSmall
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
                                    font.pixelSize: Design.fontSmall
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
                                        height: Math.round(56 * Design.uiScale)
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
                                                font.pixelSize: Design.fontLabel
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
                                                font.pixelSize: Design.fontCaption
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
                                                buttonSize: Math.round(28 * Design.uiScale)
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
                                        height: Math.round(40 * Design.uiScale)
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
                                        width: Math.round(150 * Design.uiScale)
                                        height: Math.round(40 * Design.uiScale)
                                        fieldHeight: Math.round(40 * Design.uiScale)
                                        options: root.asr.customCommandActions
                                        value: root.customAction
                                        onSelected: function (value) {
                                            root.customAction = value
                                        }
                                    }

                                    Field {
                                        id: customTranslation
                                        objectName: "customCommandTranslation"
                                        width: Math.round(84 * Design.uiScale)
                                        height: Math.round(40 * Design.uiScale)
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
                                        height: Math.round(40 * Design.uiScale)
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
                                    width: Math.round(250 * Design.uiScale)
                                    fieldHeight: Math.round(36 * Design.uiScale)
                                    height: Math.round(36 * Design.uiScale)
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
                                description: "KJV and ASV are public domain. OYCB, BIUO and BSRK are bundled under CC BY-SA 4.0. ESV, NASB, NIV, NKJV and NLT are bundled under the publisher authorization recorded in the release notices; their copyright lines are retained and shown below."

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
                                font.pixelSize: Design.fontTitle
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
                                    font.pixelSize: Design.fontCaption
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
                                description: "Keyboard shortcuts are available throughout LVX."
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
                                        width: Math.round(52 * Design.uiScale)
                                        height: Math.round(26 * Design.uiScale)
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
                                            font.pixelSize: Design.fontCaption
                                        }
                                    }
                                }
                            }

                            SettingsRow {
                                label: "About LVX"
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
                                               + " · LVX opens a prefilled issue; you review and submit it on GitHub."
                                             : "Not configured. Set LVX_GITHUB_REPOSITORY (owner/repo) or add feedback.json with {\"repository\": \"owner/repo\"}. Nothing will be opened until then."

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
                                    width: Math.round(200 * Design.uiScale)
                                    fieldHeight: Math.round(36 * Design.uiScale)
                                    height: Math.round(36 * Design.uiScale)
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
                                    width: Math.round(340 * Design.uiScale)
                                    height: Math.round(40 * Design.uiScale)
                                    placeholderText: "Summary"
                                }
                            }

                            Text {
                                width: parent.width
                                text: "Message"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontHeading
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
                                    font.pixelSize: Design.fontBody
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
                                    font.pixelSize: Design.fontBody
                                    wrapMode: Text.WordWrap
                                }
                            }

                            SettingsRow {
                                label: "Attach diagnostics"
                                description: "Optional: LVX version, OS, renderer, model readiness. Never microphone audio, transcript, Bible history, account data or keys."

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
                                    text: "Nothing is submitted by LVX"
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
