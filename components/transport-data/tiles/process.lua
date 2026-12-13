node_keys = { "place", "highway", "railway", "amenity" }

way_keys = {
	"highway",
	"waterway",
	"natural",
	"landuse",
	"leisure",
	"building",
	"amenity",
	"railway"
}

function poi_class()
	if Find("amenity") == "school" then
		return "school"
	end
	local railway = Find("railway")
	if Find("highway") == "bus_stop" or railway == "tram_stop" or railway == "halt" or railway == "station" then
		return "stop"
	end
	return ""
end

function write_poi(class)
	Attribute("class", class)
	local name = Find("name")
	if name ~= "" then
		Attribute("name", name)
	end
	if class == "school" then
		MinZoom(11)
	else
		MinZoom(13)
	end
end

function node_function()
	local place = Find("place")
	if place ~= "" then
		Layer("place")
		Attribute("class", place)
		Attribute("name", Find("name"))
	end

	local poi = poi_class()
	if poi ~= "" then
		Layer("poi")
		write_poi(poi)
	end
end

function way_function()
	local highway = Find("highway")
	if highway ~= "" then
		Layer("transportation", false)
		Attribute("class", highway)
		local name = Find("name")
		if name ~= "" then
			Attribute("name", name)
		end
	end

	local waterway = Find("waterway")
	if waterway ~= "" then
		Layer("waterway", false)
		Attribute("class", waterway)
		Attribute("name", Find("name"))
	end

	if Find("natural") == "water" or Find("landuse") == "reservoir" then
		Layer("water", true)
		Attribute("class", Find("water"))
		Attribute("name", Find("name"))
	end

	local landuse = Find("landuse")
	if landuse ~= "" then
		Layer("landuse", true)
		Attribute("class", landuse)
		Attribute("name", Find("name"))
	end

	if Find("building") ~= "" then
		Layer("building", true)
	end

	local poi = poi_class()
	if poi ~= "" and IsClosed() then
		LayerAsCentroid("poi")
		write_poi(poi)
	end
end
