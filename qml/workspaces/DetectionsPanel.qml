import QtQuick
import QtQuick.Controls
import "../components"

/*
 * VSL "Recent detections" panel: reference, preview, queue/present.
 *
 * This build has no speech-recognition engine, so rows are sample data. They
 * are labelled SIMULATED and carry no confidence score. A confidence figure is
 * shown only when a real engine supplied one (`hasConfidence`); the field is
 * otherwise an em dash, never an invented percentage.
 */
PanelFrame {
    id: root

    title: "Recent detections"
    // VSL header: px-[16px] py-[20px] around a 14 px title = 54 px.
    headerInset: 3
    readonly property bool narrowHeader: width < 240

    empty: list.count === 0
    emptyIcon: "history"
    emptyTitle: "No detections yet"
    emptyHint: "Verses heard while listening appear here."

    headerRight: Item {
        width: clearIcon.width + (clearLabel.visible ? clearLabel.implicitWidth + 4 : 0) + 8
        height: Math.round(20 * Design.uiScale)

        Icon {
            id: clearIcon
            name: "close"
            size: 12
            color: Design.textPrimary
            anchors.verticalCenter: parent.verticalCenter
        }

        Text {
            id: clearLabel
            visible: !root.narrowHeader
            anchors.left: clearIcon.right
            anchors.leftMargin: 4
            anchors.verticalCenter: parent.verticalCenter
            text: "Clear all"
            color: Design.textPrimary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontLabel
            font.weight: Font.Medium
        }

        MouseArea {
            id: clearArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: App.workspace.clearDetections()
        }

        ToolTip.visible: clearArea.containsMouse
        ToolTip.text: "Clear all detections"
        ToolTip.delay: 450
    }

    ListView {
        id: list
        anchors.fill: parent
        clip: true
        model: App.workspace.detections
        boundsBehavior: Flickable.StopAtBounds
        spacing: 0

        ScrollBar.vertical: VslScrollBar { }

        delegate: Item {
            id: row
            required property var modelData

            // VSL row box: pt-[20px] pb-[20px] pl-[16px] pr-[18px].
            width: list.width
            height: content.height + 40

            // Selecting here is what Enter sends; the buttons below stay on top
            // of this background area and keep their own clicks.
            Rectangle {
                anchors.fill: parent
                color: row.modelData.id === App.workspace.selectedId
                       ? Design.surface1 : "transparent"
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: App.workspace.selectRow({"kind": row.modelData.kind,
                                                     "id": row.modelData.id,
                                                     "index": row.modelData.index})
            }

            Column {
                id: content
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                // VSL row geometry: pl-[16px] pr-[18px] pt-[20px]
                // pb-[20px], content gap-[8px], meta block gap-[6px].
                anchors.leftMargin: 16
                anchors.rightMargin: 18
                anchors.topMargin: 20
                spacing: 8

                Column {
                    width: parent.width
                    spacing: 6

                    Row {
                        spacing: 6

                        Rectangle {
                            width: 8
                            height: 8
                            radius: 4
                            color: row.modelData.hasConfidence ? Design.confidence : Design.textTertiary
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            text: row.modelData.reference.toUpperCase()
                            color: Design.textPrimary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontCaption
                            font.weight: Font.Medium
                            font.letterSpacing: -0.1 * Design.trackingScale
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        Text {
                            visible: row.modelData.simulated
                            text: "SIMULATED"
                            color: Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontCaption
                            font.weight: Font.Medium
                            font.letterSpacing: -0.1 * Design.trackingScale
                            anchors.verticalCenter: parent.verticalCenter
                        }

                        // Every real confidence reading uses the shared semantic
                        // green, never an invented value.
                        Text {
                            objectName: "detectionConfidence"
                            visible: row.modelData.hasConfidence
                            text: row.modelData.confidenceText
                            color: Design.confidence
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontCaption
                            font.weight: Font.Medium
                            font.letterSpacing: -0.1 * Design.trackingScale
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    Text {
                        width: parent.width
                        text: row.modelData.text
                        color: Design.textPrimary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
                        font.letterSpacing: -0.36 * Design.trackingScale
                        lineHeight: 1.6
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                }

                Row {
                    spacing: 4

                    // VSL: AddIcon + "Add to queue", pl-8 pr-10.
                    PillButton {
                        label: "Add to queue"
                        icon: "plus"
                        leftPadding: 8
                        rightPadding: 10
                        onClicked: App.workspace.queueRow(row.modelData)
                    }

                    // VSL: NextIcon + "Present", pl-6 pr-8.
                    PillButton {
                        label: "Present"
                        icon: "present"
                        leftPadding: 6
                        rightPadding: 8
                        onClicked: App.presentManualRow(row.modelData)
                    }
                }
            }

            Rectangle {
                anchors.bottom: parent.bottom
                width: parent.width
                height: 1.25
                color: Design.borderSubtle
            }
        }
    }

    // Reference A leaves an empty detection panel genuinely blank; the old
    // explanatory paragraph is exposed to assistive technology instead of
    // being painted into the content surface.
    Accessible.name: "Recent detections"
    Accessible.description: "Empty. Passages presented from the voice or the browser appear here."
}
