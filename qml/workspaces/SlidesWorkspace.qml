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
    readonly property string selectedId: deck.selectedId
    readonly property int selectedIndex: deck.selectedIndex

    // Keep the selected (and, while presenting, live) slide in view: Page Down
    // from a remote must not move the live slide out of sight.
    onSelectedIndexChanged: if (selectedIndex >= 0)
                                slideList.positionViewAtIndex(selectedIndex, ListView.Contain)
    readonly property bool editing: slideTitle.activeFocus || slideBody.activeFocus
                                    || deckNameField.activeFocus

    // True while the editors are being loaded from the model, so that loading
    // is never mistaken for typing.
    property bool loadingEditors: false

    // Save what was typed to the slide it was typed for. Only keystrokes are
    // saved (each editor records the typed text and that slide's id when the
    // operator types), never whatever the editor shows at the moment of the
    // save: by then the selection may already have moved and the editor may
    // already hold another slide's text.
    function commitEdits() {
        titleTimer.stop()
        bodyTimer.stop()
        if (slideTitle.dirty) {
            slideTitle.dirty = false
            root.deck.setSlideTitleById(slideTitle.typedId, slideTitle.typedText)
        }
        if (slideBody.dirty) {
            slideBody.dirty = false
            root.deck.setSlideBodyById(slideBody.typedId, slideBody.typedText)
        }
    }

    function recordTyping(editor, timer) {
        if (!editor.activeFocus || root.loadingEditors)
            return
        editor.typedId = editor.editId
        editor.typedText = editor.text
        editor.dirty = true
        timer.restart()
    }

    function showMessage() {
        if (root.deck.message !== "")
            App.notify(root.deck.message)
    }

    function step(delta) {
        root.commitEdits()
        var moved = delta > 0 ? root.deck.nextSlide() : root.deck.previousSlide()
        if (!moved)
            root.showMessage()
    }

    // Selection moved (list click, Next, delete): save the old slide's text,
    // then load the new slide into the editors even while they have focus.
    onSelectedIdChanged: {
        root.commitEdits()
        root.loadingEditors = true
        slideTitle.editId = root.selectedId
        slideBody.editId = root.selectedId
        slideTitle.text = root.deck.selectedTitle
        slideBody.text = root.deck.selectedBody
        root.loadingEditors = false
    }

    Component.onCompleted: {
        slideTitle.editId = root.selectedId
        slideBody.editId = root.selectedId
    }

    Timer { id: titleTimer; interval: 300; onTriggered: root.commitEdits() }
    Timer { id: bodyTimer; interval: 300; onTriggered: root.commitEdits() }

    // Presenter remotes send Page Down / Page Up; arrows work too. Off while
    // typing, so the arrows still move the text cursor.
    Shortcut {
        sequences: ["PgDown", "Right"]  // Qt's names for Page Down and →
        enabled: App.ui.feature === "slides" && App.ui.overlay === "" && !root.editing
        onActivated: root.step(1)
    }

    Shortcut {
        sequences: ["PgUp", "Left"]
        enabled: App.ui.feature === "slides" && App.ui.overlay === "" && !root.editing
        onActivated: root.step(-1)
    }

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
                        height: Math.round(36 * Design.uiScale)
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

                    // A deck holds a whole service; deleting it takes a second
                    // click within four seconds.
                    AppButton {
                        id: deleteDeckButton
                        objectName: "deleteDeck"
                        property bool armed: false
                        label: armed ? "Confirm delete" : "Delete"
                        compact: true
                        variant: "danger"
                        icon: "trash"
                        enabled: root.deck.decks.length > 1
                        onClicked: {
                            if (!armed) {
                                armed = true
                                disarm.restart()
                                App.notify("Click Confirm delete to remove " + root.deck.deckName)
                                return
                            }
                            armed = false
                            disarm.stop()
                            root.deck.deleteDeck()
                            App.notify(root.deck.message)
                        }

                        Timer {
                            id: disarm
                            interval: 4000
                            onTriggered: deleteDeckButton.armed = false
                        }
                    }
                }

                ListView {
                    id: deckList
                    width: parent.width
                    height: Math.round(42 * Design.uiScale)
                    orientation: ListView.Horizontal
                    spacing: 6
                    clip: true
                    model: root.deck.decks

                    ScrollBar.horizontal: VslScrollBar { }

                    delegate: Rectangle {
                        required property var modelData
                        width: Math.max(108, deckText.implicitWidth + 24)
                        height: Math.round(36 * Design.uiScale)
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
                            font.pixelSize: Design.fontSmall
                            elide: Text.ElideRight
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                root.commitEdits()
                                root.deck.selectDeck(modelData.index)
                            }
                        }
                    }
                }

                Text {
                    width: parent.width
                    text: root.deck.slides.length + " slide(s) · click to edit · "
                          + "Page Down / Page Up or ← → to move the live slide"
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontSmall
                    elide: Text.ElideRight
                }

                // The slide list takes whatever height the panel has left, so
                // a real service deck is visible without scrolling a small box.
                ListView {
                    id: slideList
                    objectName: "slideList"
                    readonly property real otherHeight: {
                        var total = 0
                        var count = 0
                        for (var i = 0; i < editor.children.length; ++i) {
                            var child = editor.children[i]
                            if (child === slideList || !child.visible)
                                continue
                            total += child.height
                            count += 1
                        }
                        return total + editor.spacing * count
                    }
                    width: parent.width
                    height: Math.max(126, editor.parent.height - editor.y - 12 - otherHeight)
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
                        objectName: "slideRow:" + modelData.index
                        width: slideList.width
                        height: Math.round(38 * Design.uiScale)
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
                                width: Math.round(24 * Design.uiScale)
                                text: modelData.number
                                color: Design.textTertiary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontCaption
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            // Title if set, else the slide's first line.
                            Text {
                                width: parent.width - 46 - (liveBadge.visible ? liveBadge.width + 8 : 0)
                                text: modelData.empty && modelData.title.length === 0
                                      ? "Empty slide" : modelData.label
                                color: modelData.empty ? Design.textTertiary : Design.textPrimary
                                font.family: Design.uiFamily
                                font.pixelSize: Design.fontLabel
                                font.italic: modelData.empty
                                elide: Text.ElideRight
                                anchors.verticalCenter: parent.verticalCenter
                            }

                            Rectangle {
                                id: liveBadge
                                objectName: "slideLiveBadge"
                                visible: modelData.live === true
                                width: liveText.implicitWidth + 12
                                height: Math.round(20 * Design.uiScale)
                                radius: 4
                                color: Design.live
                                anchors.verticalCenter: parent.verticalCenter

                                Text {
                                    id: liveText
                                    anchors.centerIn: parent
                                    text: "LIVE"
                                    color: "#ffffff"
                                    font.family: Design.uiFamily
                                    font.pixelSize: Design.fontCaption
                                    font.weight: Font.Medium
                                }
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                root.commitEdits()
                                root.deck.selectSlide(modelData.index)
                            }
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: root.deck.slides.length === 0
                        text: "No slides yet. Add one to begin."
                        color: Design.monitorText
                        opacity: 0.78
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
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
                    height: Math.round(38 * Design.uiScale)
                    property string editId: ""
                    property string typedId: ""
                    property string typedText: ""
                    property bool dirty: false
                    placeholderText: "Slide name (not shown on screen)"
                    text: root.deck.selectedTitle
                    enabled: root.deck.hasSelection
                    onTextChanged: root.recordTyping(slideTitle, titleTimer)
                    onEditingFinished: root.commitEdits()
                    onActiveFocusChanged: if (!activeFocus) root.commitEdits()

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
                            property string editId: ""
                            property string typedId: ""
                            property string typedText: ""
                            property bool dirty: false
                            color: Design.textPrimary
                            placeholderText: "Write the slide text"
                            placeholderTextColor: Design.textTertiary
                            font.family: Design.uiFamily
                            font.pixelSize: Design.fontBody
                            wrapMode: TextArea.Wrap
                            selectByMouse: true
                            text: root.deck.selectedBody
                            enabled: root.deck.hasSelection
                            background: null
                            onTextChanged: root.recordTyping(slideBody, bodyTimer)
                            onEditingFinished: root.commitEdits()
                            onActiveFocusChanged: if (!activeFocus) root.commitEdits()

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

                    // Present the slide being edited. If it is already on
                    // screen the button says so, and turns into "Update live"
                    // once its text has been changed.
                    AppButton {
                        id: presentButton
                        objectName: "presentSlide"
                        readonly property bool hasText: slideBody.text.trim().length > 0
                        readonly property bool showing: root.deck.selectedIsLive
                                                        && !root.deck.liveOutdated
                                                        && slideBody.text.trim() === root.deck.selectedBody
                        label: showing ? "Live"
                               : (root.deck.selectedIsLive ? "Update live" : "Present")
                        variant: "primary"
                        icon: "play"
                        enabled: root.deck.hasSelection && hasText && !showing
                        onClicked: {
                            root.commitEdits()
                            root.deck.presentSelected()
                            App.notify(root.deck.message)
                        }
                    }

                    // Previous / Next move from the slide on screen (or, before
                    // presenting, from the selected one) and skip empty slides.
                    AppButton {
                        objectName: "previousSlide"
                        label: "Previous"
                        compact: true
                        enabled: root.deck.slides.length > 0
                        onClicked: root.step(-1)
                    }

                    AppButton {
                        objectName: "nextSlide"
                        label: "Next"
                        compact: true
                        enabled: root.deck.slides.length > 0
                        onClicked: root.step(1)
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
                    objectName: "slideLiveHint"
                    width: parent.width
                    visible: root.deck.presenting && root.deck.liveOutdated
                    text: "The slide on screen has been edited. Select it and click Update live to show the change."
                    color: Design.meterMid
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
                    wrapMode: Text.WordWrap
                }

                Text {
                    width: parent.width
                    text: "Slides use the shared presentation canvas. Stopping restores the Scripture that was live before the deck started."
                    color: Design.textTertiary
                    font.family: Design.uiFamily
                    font.pixelSize: Design.fontCaption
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
                        // Follows the editor as you type, not the saved text.
                        // Empty without a slide: the hint below says what to do.
                        text: root.deck.hasSelection ? slideBody.text : ""
                        reference: ""  // slides show their text only, as on the output
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: !root.deck.hasSelection || slideBody.text.trim() === ""
                        text: root.deck.hasSelection ? "Write slide text to preview it"
                                                     : "Add a slide to begin"
                        color: Design.textTertiary
                        font.family: Design.uiFamily
                        font.pixelSize: Design.fontLabel
                    }
                }
            }
        }
    }
}
