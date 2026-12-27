const events = [
  {
    "id": "fixed:summon",
    "title": "召唤之夜",
    "requires": {
      "world.chapter": [
        ">=",
        1
      ],
      "world.place": [
        "in",
        [
          "warehouse"
        ]
      ],
      "world.present": [
        "has_all",
        [
          "shirou",
          "saber"
        ]
      ]
    }
  },
  {
    "id": "fixed:first_contact",
    "title": "最初的敌手",
    "requires": {
      "world.chapter": [
        ">=",
        1
      ],
      "world.place": [
        "in",
        [
          "warehouse",
          "shirou_house"
        ]
      ],
      "world.present": [
        "has_all",
        [
          "saber",
          "lancer"
        ]
      ]
    }
  },
  {
    "id": "fixed:grail_cost",
    "title": "圣杯的代价",
    "requires": {
      "world.chapter": [
        ">=",
        2
      ],
      "world.place": [
        "in",
        [
          "church"
        ]
      ],
      "world.present": [
        "has_all",
        [
          "shirou",
          "saber",
          "kotomine",
          "rin"
        ]
      ]
    }
  },
  {
    "id": "fixed:three_split",
    "title": "三条裂痕",
    "requires": {
      "world.chapter": [
        ">=",
        3
      ],
      "world.place": [
        "in",
        [
          "night_town"
        ]
      ],
      "world.present": [
        "has_all",
        [
          "saber"
        ]
      ]
    }
  },
  {
    "id": "fixed:grail_manifest",
    "title": "圣杯显现",
    "requires": {
      "world.chapter": [
        ">=",
        4
      ],
      "world.place": [
        "in",
        [
          "cavern",
          "church"
        ]
      ],
      "world.present": [
        "has_all",
        [
          "shirou",
          "saber"
        ]
      ]
    }
  }
];