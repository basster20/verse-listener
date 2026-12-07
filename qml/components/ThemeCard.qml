import QtQuick
import QtQuick.Controls
import "../slide"

/* Theme card: live-rendered 16:9 thumbnail plus name/menu caption strip. */
Item {
    id: root

    objectName: "themeCard"

    property var theme: null
    property string themeName: ""
    property bool selected: false
    property bool builtIn: false
    property string previewText: "In the beginning God created the heaven and the earth"
    property string previewReference: "Genesis 1:1 (KJV)"

    signal activated()
    signal duplicateRequested()
    signal deleteRequested()

    // DESIGN_SPEC §3: 16:9 thumbnail plus a 56 px caption row; the caption
    // grows with the interface scale so its type keeps the same margins.
    implicitHeight: thumbHeight + Math.round(56 * Design.uiScale)
    readonly property real thumbHeight: width * 9 / 16
    readonly property bool hovered: hoverArea.containsMouse

    Rectangle {
        objectName: "themeCardSurface"
        anchors.fill: parent
        radius: 10
        color: Design.surface1
        border.width: root.selected ? 2 : 1
        border.color: root.selected ? Design.accent
                    : root.hovered ? Design.surface3 : Design.surface2
        clip: true

        Item {
            id: thumb
            objectName: "themeCardThumb"
            width: parent.width
            height: root.thumbHeight
            clip: true

            Slide {
                anchors.fill: parent
                theme: root.theme
                text: root.previewText
                reference: root.previewReference
            }
        }

        MouseArea {
            id: hoverArea
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton
            cursorShape: Qt.PointingHandCursor
            onClicked: root.activated()
        }

        Rectangle {
            objectName: "themeCardCaption"
            anchors.top: thumb.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            color: Design.bgDeep

            Text {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.right: menuButton.left
                anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                text: root.themeName
                color: Design.textPrimary
                elide: Text.ElideRight
                font.family: Design.uiFamily
                font.pixelSize: Design.fontLabel
                font.weight: Font.Medium
            }

            Text {
                visible: root.builtIn
                anchors.right: menuButton.left
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                text: "BUILT-IN"
                color: Design.textTertiary
                font.family: Design.uiFamily
                font.pixelSize: Design.fontTiny
                font.letterSpacing: 0.6
            }

            Item {
                id: menuButton
                width: Math.round(30 * Design.uiScale)
                height: Math.round(30 * Design.uiScale)
                anchors.right: parent.right
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter

                Rectangle {
                    anchors.fill: parent
                    radius: 6
                    color: menuMouse.containsMouse ? Design.surface2 : "transparent"
                }

                Icon {
                    anchors.centerIn: parent
                    name: "more"
                    size: 16
                    color: menuMouse.containsMouse ? Design.textPrimary : Design.textSecondary
                }

                MouseArea {
                    id: menuMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: menu.visible ? menu.close() : menu.open()
                }

                Popup {
                    id: menu
                    parent: menuButton
                    x: menuButton.width - width
                    y: {
                        // Flip below the button when there is no room above it
                        // (cards at the top of a scrolled library).
                        var origin = menuButton.mapToItem(null, 0, 0)
                        return origin.y - menu.height - 4 < 8 ? menuButton.height + 8 : -menu.height - 4
                    }
                    width: Math.round(168 * Design.uiScale)
                    padding: 6
                    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

                    background: Rectangle {
                        radius: 10
                        color: Design.surface1
                        border.width: 1
                        border.color: Design.borderSubtle
                    }

                    contentItem: Column {
                        spacing: 2

                        Repeater {
                            model: [
                                { label: "Duplicate", icon: "copy", action: "duplicate" },
                                { label: "Delete", icon: "trash", action: "delete", enabledKey: !root.builtIn }
                            ]

                            delegate: Item {
                                required property var modelData
                                width: menu.width - 12
                                height: Math.round(32 * Design.uiScale)
                                opacity: modelData.enabledKey === false ? 0.4 : 1

                                Rectangle {
                                    anchors.fill: parent
                                    radius: 6
                                    color: itemMouse.containsMouse && modelData.enabledKey !== false
                                           ? Design.surface2 : "transparent"
                                }

                                Row {
                                    anchors.left: parent.left
                                    anchors.leftMargin: 8
                                    anchors.verticalCenter: parent.verticalCenter
                                    spacing: 8

                                    Icon {
                                        name: modelData.icon
                                        size: 13
                                        color: Design.textSecondary
                                        anchors.verticalCenter: parent.verticalCenter
                                    }

                                    Text {
                                        text: modelData.label
                                        color: Design.textPrimary
                                        font.family: Design.uiFamily
                                        font.pixelSize: Design.fontLabel
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }

                                MouseArea {
                                    id: itemMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (modelData.enabledKey === false)
                                            return
                                        menu.close()
                                        if (modelData.action === "duplicate")
                                            root.duplicateRequested()
                                        else
                                            root.deleteRequested()
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

    }
}
