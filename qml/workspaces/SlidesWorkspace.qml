import QtQuick
import QtQuick.Controls
import "../components"
import "../slide"

/*
 * Slide decks are authored here and presented through App.slides. The preview
 * and the program canvas both use the same Slide component and the existing
 * PresentationService, so a slide reaches Direct, HDMI and NDI without a second
 * renderer or output state.
 */
Item {
    id: root

    readonly property int outerMargin: Design.workspaceMargin
    readonly property int gutter: 4
    readonly property int libraryWidth: Math.round((width - outerMargin * 2 - gutter) * 0.58)
    readonly property var deck: App.slides

    Row {
        anchors.fill: parent
        anchors.margins: root.outerMargin
        spacing: root.gutter

        PanelFrame {
            width: root.libraryWidth
            height: parent.height
            title: "Slide deck"

            Column {
                id: editor
                x: 14
                y: 10
                width: parent.width - 28
                spacing: 8

                Row {
                    width: parent.width
                    spacing: 8

                    Field {
                        id: deckNameField
                        objectName: "deckName"
                        width: Math.max(60, parent.width - newDeckButton.width
                                        - deleteDeckButton.width - 16)
                        height: 36
                        placeholderText: "Deck name"
                        text: root.deck.deckName
                        anchors.verticalCenter: parent.verticalCenter
                        onEditingFinished: root.deck.renameDeck(text)
                        onActiveFocusChanged: {
                            if (!activeFocus)
                                root.deck.renameDeck(text)
                        }

                        Binding {
                            target: deckNameField
                            property: "text"
                            value: root.deck.deckName
                            when: !deckNameField.activeFocus
                        }
                    }

                    AppButton {
                        id: newDeckButton
                        label: "New deck"
                        compact: true
                        icon: "plus"
                        onClicked: {
                            root.deck.createDeck("")
                            App.notify(root.deck.message)
                        }
                    }

                    AppButton {
                        id: deleteDeckButton
                        label: "Delete"
                        compact: true
                        variant: "danger"
                        icon: "trash"
                        onClicked: {
                            root.deck.deleteDeck()
                            App.notify(root.deck.message)
                        }
                    }
                }

                ListView {
                    id: deckList
                    width: parent.width
                    height: 42
                    orientation: ListView.Horizontal
                    spacing: 6
                    clip: true
                    model: root.deck.decks

                    ScrollBar.horizontal: VslScrollBar { }

                    delegate: Rectangle {
                        required property var modelData
                        width: Math.max(108, deckText.implicitWidth + 24)
                        height: 36
                        radius: 8
                        color: modelData.index === root.deck.activeDeck
                               ? Design.accent : Design.buttonBg
                        border.width: 1
                        border.color: modelData.index === root.deck.activeDeck
                                      ? Design.accent : Design.buttonBorder

                        Text {
                            id: deckText
                            anchors.centerIn: parent
                            width: parent.width - 20
                            text: modelData.name + " · " + modelData.slideCount
                            color: modelData.index === root.deck.activeDeck
                                   ? "#ffffff" : Design.textSecondary
                            font.family: Design.uiFamily
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.deck.selectDeck(modelData.index)
                        }
                    }
                }

                Text {
                    width: parent.width
                    text: root.deck.slides.length + " slide(s) · select one to edit"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: 11
                }

                ListView {
                    id: slideList
                    width: parent.width
                    height: 126
                    spacing: 4
                    clip: true
                    model: root.deck.slides

                    ScrollBar.vertical: VslScrollBar {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                    }

                    delegate: Rectangle {
                        required property var modelData
                        width: slideList.width
                        height: 38
                        radius: 7
                        color: modelData.index === root.deck.selectedIndex
                               ? Design.surface3 : Design.surface1
                        border.width: 1
                        border.color: modelData.index === root.deck.selectedIndex
                                      ? Design.accent : Design.borderSubtle

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 8
                            spacing: 8

                            Text {
                                width: 24
                                text: modelData.number
                                color: Design.textTertiary
                                font.family: Design.uiFamily
                                font.pixelSize: 10
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Text {
                                width: parent.width - 46
                                text: modelData.title.length > 0
                                      ? modelData.title : "(untitled slide)"
                                color: Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: 12
                                elide: Text.ElideRight
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.deck.selectSlide(modelData.index)
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: root.deck.slides.length === 0
                        text: "No slides yet. Add one to begin."
                        color: Design.monitorText
                        opacity: 0.78
                        font.family: Design.uiFamily
                        font.pixelSize: 12
                    }
                }

                Row {
                    width: parent.width
                    spacing: 6

                    AppButton {
                        label: "Add slide"
                        compact: true
                        icon: "plus"
                        onClicked: root.deck.addSlide()
                    }

                    AppButton {
                        label: "Up"
                        compact: true
                        enabled: root.deck.selectedIndex > 0
                        onClicked: root.deck.moveSlideUp(root.deck.selectedIndex)
                    }

                    AppButton {
                        label: "Down"
                        compact: true
                        enabled: root.deck.selectedIndex >= 0
                                 && root.deck.selectedIndex < root.deck.slides.length - 1
                        onClicked: root.deck.moveSlideDown(root.deck.selectedIndex)
                    }

                    AppButton {
                        label: "Delete slide"
                        compact: true
                        variant: "danger"
                        enabled: root.deck.hasSelection
                        onClicked: root.deck.deleteSlide(root.deck.selectedIndex)
                    }
                }

                Field {
                    id: slideTitle
                    objectName: "slideTitle"
                    width: parent.width
                    height: 38
                    placeholderText: "Slide title"
                    text: root.deck.selectedTitle
                    enabled: root.deck.hasSelection
                    onEditingFinished: root.deck.setSlideTitle(text)
                    onActiveFocusChanged: {
                        if (!activeFocus && root.deck.hasSelection)
                            root.deck.setSlideTitle(text)
                    }

                    Binding {
                        target: slideTitle
                        property: "text"
                        value: root.deck.selectedTitle
                        when: !slideTitle.activeFocus
                    }
                }

                Rectangle {
                    width: parent.width
                    height: 148
                    radius: 8
                    color: Design.inputBg
                    border.width: 1
                    border.color: Design.borderSubtle
                    clip: true

                    ScrollView {
                        anchors.fill: parent
                        anchors.margins: 8
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        ScrollBar.vertical: VslScrollBar { }

                        TextArea {
                            id: slideBody
                            objectName: "slideBody"
                            color: Design.textPrimary
                            placeholderText: "Write the slide text"
                            placeholderTextColor: Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: 13
                            wrapMode: TextArea.Wrap
                            selectByMouse: true
                            text: root.deck.selectedBody
                            enabled: root.deck.hasSelection
                            background: null
                            onEditingFinished: root.deck.setSlideBody(text)
                            onActiveFocusChanged: {
                                if (!activeFocus && root.deck.hasSelection)
                                    root.deck.setSlideBody(text)
                            }

                            Binding {
                                target: slideBody
                                property: "text"
                                value: root.deck.selectedBody
                                when: !slideBody.activeFocus
                            }
                        }
                    }
                }

                Row {
                    width: parent.width
                    spacing: 6

                    AppButton {
                        label: root.deck.presenting ? "Restart" : "Present"
                        variant: "primary"
                        icon: "play"
                        enabled: root.deck.hasSelection && root.deck.selectedBody.trim().length > 0
                        onClicked: {
                            root.deck.presentSelected()
                            App.notify(root.deck.message)
                        }
                    }

                    AppButton {
                        label: "Previous"
                        compact: true
                        enabled: root.deck.selectedIndex > 0
                        onClicked: root.deck.previousSlide()
                    }

                    AppButton {
                        label: "Next"
                        compact: true
                        enabled: root.deck.selectedIndex >= 0
                                 && root.deck.selectedIndex < root.deck.slides.length - 1
                        onClicked: root.deck.nextSlide()
                    }

                    AppButton {
                        label: "Stop"
                        compact: true
                        icon: "stop"
                        variant: "soft"
                        enabled: root.deck.presenting
                        onClicked: {
                            root.deck.stopPresentation()
                            App.notify(root.deck.message)
                        }
                    }
                }

                Text {
                    width: parent.width
                    text: "Slides use the shared presentation canvas. Stopping restores the Scripture that was live before the deck started."
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: 10
                    lineHeight: 1.45
                    wrapMode: Text.WordWrap
                }
            }
        }

        PanelFrame {
            width: parent.width - root.libraryWidth - root.gutter
            height: parent.height
            title: "Slide preview"

            Item {
                anchors.fill: parent
                anchors.margins: Math.max(8, Design.panelPadding - 4)

                Rectangle {
                    anchors.centerIn: parent
                    width: Math.min(parent.width, parent.height * 16 / 9)
                    height: width * 9 / 16
                    color: Design.monitorBg
                    radius: 4
                    border.width: 1
                    border.color: Design.monitorBorder
                    clip: true

                    TransitioningSlide {
                        anchors.fill: parent
                        theme: App.themes.activeTheme
                        text: root.deck.hasSelection ? root.deck.selectedBody
                                                      : "Add a slide to preview it here."
                        reference: root.deck.hasSelection ? root.deck.selectedTitle : ""
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: !root.deck.hasSelection || root.deck.selectedBody.trim() === ""
                        text: root.deck.hasSelection ? "Write slide text to preview it"
                                                     : "Add a slide to begin"
                        color: Design.textTertiary
                        font.family: Design.uiFamily
                        font.pixelSize: 12
                    }
                }
            }
        }
    }
}
