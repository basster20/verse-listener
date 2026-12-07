import QtQuick
import QtQuick.Controls
import "../components"

/*
 * Outputs sheet: one exclusive output mode, one canvas resolution, one target.
 *
 * The mode selector is the single authority. Selecting a mode asks
 * App.output.activate(); the manager tears the previous backend down before the
 * new one starts, so this sheet never has to coordinate windows or senders.
 * Only the active (or selected, before it is started) mode's controls are shown.
 */
Modal {
    id: root

    title: "Outputs"
    cardWidth: 920
    cardHeight: 780
    onClosed: App.ui.closeOverlay()

    readonly property string selected: App.output.selectedMode
    readonly property bool needsDisplay: selected === "direct" || selected === "hdmi"

    /* ------------------------------------------------------------- status */

    Row {
        width: parent.width
        spacing: 12

        StatusPill {
            anchors.verticalCenter: parent.verticalCenter
            text: App.output.mode === "none" ? "No output active" : App.output.modeText
            tone: App.output.mode === "none" ? Design.textTertiary
                : (App.ndi.state === "error" && App.output.mode === "ndi") ? Design.live
                : Design.success
        }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: App.output.active ? App.output.statusText : "Preview only — choose a mode below"
            color: Design.textSecondary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontSmall
        }

        Item { width: parent.width - 470; height: 1 }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: App.output.resolutionText
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontSmall
        }
    }

    /* --------------------------------------------------------------- mode */

    Column {
        width: parent.width
        spacing: 10

        FieldLabel { text: "OUTPUT MODE" }

        Row {
            width: parent.width
            spacing: 12

            Select {
                id: modeSelect
                objectName: "outputModeSelect"
                width: Math.round(260 * Design.uiScale)
                options: App.output.modeOptions
                value: root.selected
                onSelected: App.output.selectMode(value)
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 280
                wrapMode: Text.WordWrap
                text: "Only one output can be active. Switching closes the previous output before the new one starts."
                color: Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
            }
        }
    }

    /* --------------------------------------------------------- resolution */

    Column {
        width: parent.width
        spacing: 10

        FieldLabel { text: "OUTPUT RESOLUTION" }

        Row {
            width: parent.width
            spacing: 10

            Select {
                id: presetSelect
                objectName: "resolutionSelect"
                width: Math.round(210 * Design.uiScale)
                options: App.output.presetOptions
                value: App.output.preset
                onSelected: App.output.selectPreset(value)
            }

            Field {
                id: widthField
                objectName: "customWidthField"
                width: Math.round(104 * Design.uiScale)
                implicitHeight: Math.round(44 * Design.uiScale)
                visible: App.output.preset === "custom"
                text: String(App.output.customWidth)
                placeholderText: "Width"
                validator: IntValidator { bottom: 160; top: 7680 }
                onEditingFinished: App.output.setCustomWidth(parseInt(text) || App.output.customWidth)
            }

            Text {
                visible: App.output.preset === "custom"
                anchors.verticalCenter: parent.verticalCenter
                text: "×"
                color: Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontLabel
            }

            Field {
                id: heightField
                objectName: "customHeightField"
                width: Math.round(104 * Design.uiScale)
                implicitHeight: Math.round(44 * Design.uiScale)
                visible: App.output.preset === "custom"
                text: String(App.output.customHeight)
                placeholderText: "Height"
                validator: IntValidator { bottom: 90; top: 4320 }
                onEditingFinished: App.output.setCustomHeight(parseInt(text) || App.output.customHeight)
            }

            AppButton {
                visible: App.output.preset === "custom"
                label: "Apply"
                compact: true
                onClicked: App.output.applyCustom()
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: App.output.canvasText
                color: Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
            }
        }

        Text {
            width: parent.width
            visible: App.output.validationError !== ""
            text: App.output.validationError
            color: Design.live
            wrapMode: Text.WordWrap
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
        }

        Text {
            width: parent.width
            text: "The canvas is rendered at this size, independently of the operator window. Displays scale it without stretching."
            color: Design.textTertiary
            wrapMode: Text.WordWrap
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
        }
    }

    /* ----------------------------------------------------------- target */

    Column {
        width: parent.width
        spacing: 10
        visible: root.needsDisplay

        FieldLabel { text: "TARGET DISPLAY" }

        Row {
            width: parent.width
            spacing: 10

            Select {
                id: displaySelect
                objectName: "displaySelect"
                width: Math.round(340 * Design.uiScale)
                options: App.output.displayOptions
                value: App.output.displayIndex
                onSelected: App.output.setDisplay(value)
            }

            AppButton {
                label: "Rescan"
                compact: true
                onClicked: App.output.refreshDisplays()
            }

            Row {
                visible: root.selected === "direct"
                spacing: 8
                anchors.verticalCenter: parent.verticalCenter

                Toggle {
                    checked: App.output.fullscreen
                    onToggled: App.output.setFullscreen(checked)
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Full screen"
                    color: Design.textSecondary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontSmall
                }
            }
        }

        Text {
            width: parent.width
            text: App.output.displayInfo
            color: Design.textTertiary
            wrapMode: Text.WordWrap
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
        }

        Text {
            width: parent.width
            visible: App.output.scalingNote !== ""
            text: App.output.scalingNote
            color: Design.textSecondary
            wrapMode: Text.WordWrap
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
        }
    }

    /* --------------------------------------------------------------- NDI */

    Rectangle {
        width: parent.width
        height: ndiColumn.implicitHeight + 36
        radius: 12
        color: Design.bgPanel
        border.width: 1
        border.color: App.output.mode === "ndi" ? Design.accent : Design.surface2
        visible: root.selected === "ndi"

        Column {
            id: ndiColumn
            anchors.fill: parent
            anchors.margins: 18
            spacing: 12

            Row {
                width: parent.width
                spacing: 12

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "NDI output"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                }

                StatusPill {
                    anchors.verticalCenter: parent.verticalCenter
                    text: App.ndi.stateText
                    tone: App.ndi.state === "sending" ? Design.success
                        : App.ndi.state === "error" ? Design.live
                        : App.ndi.state === "stopped" ? Design.textTertiary
                        : Design.accent
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "No output window is opened in this mode"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                }

                Item { width: parent.width - 640; height: 1 }

                AppButton {
                    anchors.verticalCenter: parent.verticalCenter
                    label: App.ndi.running ? "Stop sender" : "Start sender"
                    compact: true
                    enabled: App.ndi.running || App.ndi.available
                    onClicked: {
                        if (App.ndi.running)
                            App.output.deactivate()
                        else
                            App.output.selectMode("ndi")
                    }
                }
            }

            Row {
                width: parent.width
                spacing: 12

                FieldLabel {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Source name"
                }

                Field {
                    id: ndiName
                    objectName: "ndiSourceNameField"
                    width: Math.round(260 * Design.uiScale)
                    implicitHeight: Math.round(36 * Design.uiScale)
                    anchors.verticalCenter: parent.verticalCenter
                    text: App.ndi.sourceName
                    enabled: App.ndi.available
                    onEditingFinished: {
                        App.output.setSourceName(text)
                        text = App.ndi.sourceName
                    }
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Sent as “DESKTOP (name)” to receivers"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                }
            }

            Text {
                width: parent.width
                text: App.ndi.resolution + " · " + App.ndi.frameRateText
                      + " · " + App.ndi.frames + " frames · "
                      + App.ndi.fps.toFixed(1) + " fps sent · submit "
                      + App.ndi.submitMs.toFixed(2) + " ms · present→NDI "
                      + (App.ndi.presentToSubmitMs >= 0
                         ? App.ndi.presentToSubmitMs.toFixed(0) + " ms" : "—")
                color: Design.textSecondary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontSmall
            }

            Text {
                width: parent.width
                visible: App.ndi.lastError !== ""
                text: App.ndi.lastError
                color: Design.live
                wrapMode: Text.WordWrap
                font.family: Design.uiFamily
                font.pixelSize: Design.fontSmall
            }

            Text {
                width: parent.width
                visible: !App.ndi.available
                text: App.ndi.availabilityNote
                color: Design.textTertiary
                wrapMode: Text.WordWrap
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
            }

            Text {
                width: parent.width
                text: "NDI carries the program canvas at the configured resolution: verse, theme, background, BLACK and CLEAR go out exactly as composed."
                color: Design.textTertiary
                wrapMode: Text.WordWrap
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
            }
        }
    }

    /* ------------------------------------------------------------ direct */

    Rectangle {
        width: parent.width
        height: directColumn.implicitHeight + 36
        radius: 12
        color: Design.bgPanel
        border.width: 1
        border.color: App.output.mode === "direct" ? Design.accent : Design.surface2
        visible: root.selected === "direct"

        Column {
            id: directColumn
            anchors.fill: parent
            anchors.margins: 18
            spacing: 12

            Row {
                width: parent.width
                spacing: 12

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "LVX Direct Output"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                }

                StatusPill {
                    anchors.verticalCenter: parent.verticalCenter
                    text: App.output.mode === "direct" ? (App.output.fullscreen ? "Full screen" : "Windowed") : "Stopped"
                    tone: App.output.mode === "direct" ? Design.success : Design.textTertiary
                }

                Item { width: parent.width - 470; height: 1 }

                AppButton {
                    anchors.verticalCenter: parent.verticalCenter
                    label: App.output.mode === "direct" ? "Close output" : "Open output"
                    compact: true
                    onClicked: {
                        if (App.output.mode === "direct")
                            App.output.deactivate()
                        else
                            App.output.selectMode("direct")
                    }
                }
            }

            Text {
                width: parent.width
                text: App.output.windowInfo + " · canvas " + App.output.resolutionText
                color: Design.textSecondary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontSmall
            }

            Text {
                width: parent.width
                text: "The program output window on the selected display. No NDI sender runs while this mode is active."
                color: Design.textTertiary
                wrapMode: Text.WordWrap
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
            }
        }
    }

    /* -------------------------------------------------------------- HDMI */

    Rectangle {
        width: parent.width
        height: hdmiColumn.implicitHeight + 36
        radius: 12
        color: Design.bgPanel
        border.width: 1
        border.color: App.output.mode === "hdmi" ? Design.accent : Design.surface2
        visible: root.selected === "hdmi"

        Column {
            id: hdmiColumn
            anchors.fill: parent
            anchors.margins: 18
            spacing: 12

            Row {
                width: parent.width
                spacing: 12

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "HDMI Output"
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontTitle
                    font.weight: Font.Medium
                }

                StatusPill {
                    anchors.verticalCenter: parent.verticalCenter
                    text: App.output.mode === "hdmi" ? "Full screen" : "Disabled"
                    tone: App.output.mode === "hdmi" ? Design.success : Design.textTertiary
                }

                Item { width: parent.width - 470; height: 1 }

                AppButton {
                    anchors.verticalCenter: parent.verticalCenter
                    label: App.output.mode === "hdmi" ? "Disable output" : "Enable output"
                    compact: true
                    onClicked: {
                        if (App.output.mode === "hdmi")
                            App.output.deactivate()
                        else
                            App.output.selectMode("hdmi")
                    }
                }
            }

            Text {
                width: parent.width
                text: "Full-screen presentation on the target display, drawn from the same canvas. "
                      + "The operating system display mode is never changed."
                color: Design.textTertiary
                wrapMode: Text.WordWrap
                font.family: Design.uiFamily
                font.pixelSize: Design.fontCaption
            }
        }
    }

    /* ------------------------------------------------------------- errors */

    Text {
        width: parent.width
        visible: App.output.error !== ""
        text: App.output.error
        color: Design.live
        wrapMode: Text.WordWrap
        font.family: Design.uiFamily
        font.pixelSize: Design.fontSmall
    }
}
