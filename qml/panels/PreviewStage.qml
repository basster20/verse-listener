import QtQuick
import QtQuick.Controls
import "../components"
import "../slide"

/*
 * Centre stage: dot grid, floating tool pill, verse navigator, the shared
 * Slide renderer at a selectable aspect ratio, a selection frame around the
 * computed text box, and the zoom pill. The slide is the same component the
 * output windows use; nothing here re-implements the composition.
 */
Rectangle {
    id: root

    color: Design.bgApp
    clip: true

    // The stage shares one row between the passage pill and the tool pill. On a
    // narrow designer the two would overlap (the tool pill draws over the
    // Present button), so the tool pill drops below the passage pill and the
    // side margins tighten before that.
    readonly property bool stackedTools: width < 460
    readonly property int pillMargin: stackedTools || width < 560 ? 12 : 24
    readonly property bool compactVerse: width < 340
    readonly property bool compactBottom: width < 420

    DotGrid {
        anchors.fill: parent
        visible: App.ui.grid
        opacity: 0.6
    }

    Rectangle {
        id: toolsPill
        objectName: "stageToolsPill"
        anchors.top: root.stackedTools ? versePill.bottom : parent.top
        anchors.topMargin: root.stackedTools ? 12 : 24
        anchors.right: parent.right
        anchors.rightMargin: root.pillMargin
        width: toolsRow.implicitWidth + 22
        height: Math.round(52 * Design.uiScale)
        radius: 16
        color: Design.surface1
        border.width: 1
        border.color: Design.surface2

        Row {
            id: toolsRow
            anchors.centerIn: parent
            spacing: 2

            IconButton {
                icon: "grid"
                active: App.ui.grid
                tooltip: "Toggle grid"
                onClicked: App.ui.toggleGrid()
            }

            IconButton {
                icon: "minus"
                tooltip: "Zoom out"
                onClicked: App.ui.zoomOut()
            }

            IconButton {
                icon: "plus"
                tooltip: "Zoom in"
                onClicked: App.ui.zoomIn()
            }

            IconButton {
                icon: "fit"
                tooltip: "Reset zoom"
                onClicked: App.ui.zoomReset()
            }
        }
    }

    Rectangle {
        id: versePill
        objectName: "stageVersePill"
        anchors.top: parent.top
        anchors.topMargin: 24
        anchors.left: parent.left
        anchors.leftMargin: root.pillMargin
        height: Math.round(52 * Design.uiScale)
        width: verseRow.implicitWidth + 20
        radius: 16
        color: Design.surface1
        border.width: 1
        border.color: Design.surface2

        Row {
            id: verseRow
            anchors.centerIn: parent
            spacing: 4

            IconButton {
                icon: "chevron-left"
                buttonSize: Math.round(30 * Design.uiScale)
                iconSize: 14
                tooltip: "Previous passage"
                onClicked: App.previousVerse()
            }

            Column {
                width: root.compactVerse ? 64 : implicitWidth
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1

                Text {
                    width: parent.width
                    text: App.presentation.referenceLabel
                    color: Design.textPrimary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontLabel
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                }

                Text {
                    visible: !root.compactVerse
                    text: App.presentation.statusText
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                }
            }

            IconButton {
                icon: "chevron-right"
                buttonSize: Math.round(30 * Design.uiScale)
                iconSize: 14
                tooltip: "Next passage"
                onClicked: App.nextVerse()
            }

            AppButton {
                label: "Present"
                icon: "play"
                compact: true
                variant: "primary"
                anchors.verticalCenter: parent.verticalCenter
                onClicked: App.goLive()
            }
        }
    }

    Item {
        id: stageArea
        anchors.top: toolsPill.bottom
        anchors.topMargin: 18
        anchors.bottom: bottomRow.top
        anchors.bottomMargin: 16
        anchors.left: parent.left
        anchors.right: parent.right
        clip: true

        Item {
            id: slideBox

            readonly property real availableWidth: Math.max(220, stageArea.width - 170)
            readonly property real availableHeight: Math.max(150, stageArea.height - 40)
            readonly property real fittedWidth: Math.min(availableWidth, availableHeight * App.ui.aspectRatio)

            width: fittedWidth
            height: fittedWidth / App.ui.aspectRatio
            anchors.centerIn: parent
            scale: App.ui.zoom

            Rectangle {
                anchors.fill: parent
                anchors.topMargin: 18
                radius: 4
                color: "#000000"
                opacity: 0.5
            }

            TransitioningSlide {
                id: slide
                objectName: "stageSlide"
                anchors.fill: parent
                theme: App.themes.activeTheme
                text: App.presentation.text
                reference: App.presentation.referenceLabel
            }

            Rectangle {
                x: slide.textBoxX
                y: slide.textBoxY
                width: slide.textBoxWidth
                height: slide.textBoxHeight
                color: "transparent"
                border.width: 1 / Math.max(0.4, App.ui.zoom)
                border.color: "#5b9bff"
            }

            Repeater {
                model: [[0, 0], [0.5, 0], [1, 0], [0, 0.5], [1, 0.5], [0, 1], [0.5, 1], [1, 1]]

                delegate: Rectangle {
                    required property var modelData

                    width: 7
                    height: 7
                    radius: 1.5
                    color: "#ffffff"
                    border.width: 1
                    border.color: "#5b9bff"
                    x: slide.textBoxX + modelData[0] * slide.textBoxWidth - width / 2
                    y: slide.textBoxY + modelData[1] * slide.textBoxHeight - height / 2
                }
            }
        }
    }

    Row {
        id: bottomRow
        objectName: "stageBottomBar"
        height: Math.round(44 * Design.uiScale)
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 20
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 14

        Trough {
            anchors.verticalCenter: parent.verticalCenter
            segmentHeight: Math.round(34 * Design.uiScale)
            options: [
                { value: "16:9", label: "16:9" },
                { value: "4:3", label: "4:3" },
                { value: "2.37:1", label: "2.37:1" },
                { value: "9:16", label: "9:16" }
            ]
            value: App.ui.aspect
            onSelected: App.ui.setAspect(value)
        }

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: zoomRow.implicitWidth + 20
            height: Math.round(44 * Design.uiScale)
            radius: 14
            color: Design.surface1
            border.width: 1
            border.color: Design.surface2
            visible: !root.compactBottom

            Row {
                id: zoomRow
                anchors.centerIn: parent
                spacing: 6

                IconButton {
                    icon: "minus"
                    buttonSize: Math.round(28 * Design.uiScale)
                    iconSize: 13
                    onClicked: App.ui.zoomOut()
                }

                Slider {
                    id: zoomSlider
                    // Shrinks before the aspect trough would be clipped by the
                    // stage at the smaller audited window sizes.
                    width: Math.max(36, Math.min(92, root.width - 392))
                    height: Math.round(22 * Design.uiScale)
                    anchors.verticalCenter: parent.verticalCenter
                    from: 0.5
                    to: 1.5
                    stepSize: 0.05
                    leftPadding: 0
                    rightPadding: 0
                    topPadding: 0
                    bottomPadding: 0

                    Component.onCompleted: value = App.ui.zoom
                    onMoved: App.ui.zoom = value

                    Binding {
                        target: zoomSlider
                        property: "value"
                        value: App.ui.zoom
                        when: !zoomSlider.pressed
                        restoreMode: Binding.RestoreNone
                    }

                    background: Rectangle {
                        x: 0
                        y: (zoomSlider.height - 4) / 2
                        width: zoomSlider.availableWidth
                        height: 4
                        radius: 2
                        color: Design.surface3

                        Rectangle {
                            width: zoomSlider.visualPosition * parent.width
                            height: 4
                            radius: 2
                            color: Design.accent
                        }
                    }

                    handle: Rectangle {
                        x: zoomSlider.visualPosition * (zoomSlider.availableWidth - width)
                        y: (zoomSlider.height - height) / 2
                        width: 12
                        height: 12
                        radius: 6
                        color: "#ffffff"
                    }
                }

                IconButton {
                    icon: "plus"
                    buttonSize: Math.round(28 * Design.uiScale)
                    iconSize: 13
                    onClicked: App.ui.zoomIn()
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.round(38 * Design.uiScale)
                    text: Math.round(App.ui.zoom * 100) + "%"
                    color: Design.textSecondary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontSmall
                }
            }
        }

        Text {
            id: sizeLabel
            anchors.verticalCenter: parent.verticalCenter
            visible: root.width >= 760
            text: App.ui.aspect + " · " + Math.round(slideBox.width) + "×" + Math.round(slideBox.height)
            color: Design.textTertiary
            font.family: Design.uiFamily
            font.pixelSize: Design.fontCaption
        }
    }
}
