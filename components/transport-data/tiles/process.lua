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

-- First zoom at which each highway class is written; keeps footways and service roads out of small-scale tiles.
local highway_minzoom = {
	motorway = 5, motorway_link = 8, trunk = 5, trunk_link = 8,
	primary = 7, primary_link = 9, secondary = 9, secondary_link = 10,
	tertiary = 10, tertiary_link = 11,
	unclassified = 11, residential = 11, living_street = 12,
	service = 13, track = 13, pedestrian = 13,
	footway = 14, path = 14, steps = 14, cycleway = 14, bridleway = 14,
}

local function write_if_set(key, value)
	if value ~= "" and value ~= "no" then
		Attribute(key, value)
	end
end

function way_function()
	local highway = Find("highway")
	local minzoom = highway_minzoom[highway]
	if minzoom ~= nil then
		Layer("transportation", false)
		MinZoom(minzoom)
		Attribute("class", highway)
		local name = Find("name")
		if name ~= "" then
			Attribute("name", name)
		end
		write_if_set("service", Find("service"))
		write_if_set("oneway", Find("oneway"))
		write_if_set("bridge", Find("bridge"))
		write_if_set("tunnel", Find("tunnel"))
		write_if_set("layer", Find("layer"))
		write_if_set("lanes", Find("lanes"))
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
