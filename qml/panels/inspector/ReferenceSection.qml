import QtQuick
import "../../components"

Section {
    id: root

    property var theme: null

    title: "Reference"

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Font family" }

        Select {
            width: parent.width
            options: [{ value: "", label: "Same as Scripture" }].concat(App.fontOptions)
            value: root.theme ? root.theme.refFamily : ""
            onSelected: root.theme.refFamily = value
        }
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Weight" }

        Select {
            width: parent.width
            options: [
                { value: 300, label: "Light" },
                { value: 400, label: "Regular" },
                { value: 500, label: "Medium" },
                { value: 600, label: "SemiBold" },
                { value: 700, label: "Bold" }
            ]
            value: root.theme ? root.theme.refWeight : 500
            onSelected: root.theme.refWeight = value
        }
    }

    ValueSlider {
        label: "Size"
        from: 10
        to: 96
        value: root.theme ? root.theme.refSize : 22
        suffix: " px"
        onMoved: if (root.theme) root.theme.refSize = value
    }

    ValueSlider {
        label: "Reference gap"
        from: 0
        to: 160
        value: root.theme ? root.theme.refGap : 24
        suffix: " px"
        onMoved: if (root.theme) root.theme.refGap = value
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Position" }

        Trough {
            segmentHeight: Math.round(34 * Design.uiScale)
            options: [
                { value: 0, label: "Below" },
                { value: 1, label: "Above" }
            ]
            value: root.theme ? root.theme.refPosition : 0
            onSelected: root.theme.refPosition = value
        }
    }

    Column {
        width: parent.width
        spacing: 8

        FieldLabel { text: "Colour" }

        ColorField {
            width: parent.width
            title: "Reference colour"
            value: root.theme ? root.theme.refColor : "#ffffff"
            onPicked: root.theme.refColor = color
        }
    }
}
